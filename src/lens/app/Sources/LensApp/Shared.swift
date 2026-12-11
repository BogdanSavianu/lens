import AppKit
import SwiftUI

extension Severity {
    var color: Color { switch self { case .error: .red; case .warn: .orange; case .info: .blue } }
}

extension Verdict {
    var color: Color { switch self { case .pass: .green; case .fail: .red; case .cannotJudge: .orange } }
}

struct Dot: View {
    let color: Color
    var size: CGFloat = 9
    var body: some View { Circle().fill(color).frame(width: size, height: size) }
}

/// A zoomed crop of a screenshot around a box: the box outlined in the finding's colour, the rest dimmed.
struct CropView: View {
    let image: NSImage?
    let screen: CGSize      // the screenshot in points
    let box: CGRect
    let severity: Severity

    var body: some View {
        Canvas { ctx, size in
            guard let image else { return }
            let (z, o) = Presenting.cropScale(screen: screen, box: box, frame: size)
            ctx.draw(Image(nsImage: image).resizable(),
                     in: CGRect(x: -o.x, y: -o.y, width: screen.width * z, height: screen.height * z))
            let spot = CGRect(x: box.minX * z - o.x - 4, y: box.minY * z - o.y - 4,
                              width: box.width * z + 8, height: box.height * z + 8)
            var dim = Path(CGRect(origin: .zero, size: size))
            dim.addPath(Path(roundedRect: spot, cornerRadius: 6))
            ctx.fill(dim, with: .color(.black.opacity(0.48)), style: FillStyle(eoFill: true))
            ctx.stroke(Path(roundedRect: spot, cornerRadius: 6), with: .color(severity.color), lineWidth: 2.5)
        }
        .background(.quaternary)
        .accessibilityLabel("Screenshot, zoomed on the finding")
    }
}

/// For contrast findings: the measured text and background colours, and the ratio against what's needed.
struct ContrastSample: View {
    let finding: Finding

    var body: some View {
        if let m = finding.measured, let t = m["text"]?.numbers, let b = m["background"]?.numbers,
           t.count == 3, b.count == 3, let ratio = m["ratio"]?.number {
            HStack(spacing: 10) {
                Text("Aa").font(.system(size: 15, weight: .bold))
                    .foregroundStyle(rgb(t))
                    .padding(.horizontal, 10).padding(.vertical, 3)
                    .background(rgb(b), in: .rect(cornerRadius: 7))
                    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(.black.opacity(0.12)))
                (Text("\(ratio.formatted(.number.precision(.fractionLength(0...2)))):1").bold().foregroundStyle(.primary)
                 + Text("  ·  needs \((m["needs"]?.number ?? 2.3).formatted()):1"
                        + (m["font_pt"]?.number.map { "  ·  text about \(Int($0.rounded())) pt" } ?? "")))
                    .font(.callout).foregroundStyle(.secondary)
            }
        }
    }

    private func rgb(_ a: [Double]) -> Color { Color(red: a[0] / 255, green: a[1] / 255, blue: a[2] / 255) }
}

struct CopyForAgentButton: View {
    let item: Numbered
    let runPath: String?
    @State private var copied = false

    var body: some View {
        Button(copied ? "Copied" : "Copy for agent", systemImage: copied ? "checkmark" : "doc.on.doc") {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(Presenting.agentText(item, runPath: runPath), forType: .string)
            copied = true
            Task { try? await Task.sleep(for: .seconds(1.5)); copied = false }
        }
        .controlSize(.small)
        .help("Copies the finding, the screenshot's path and the command to check it again")
    }
}

/// Filters shared by the issues and screens lists.
@Observable
final class Filters {
    var severity: Severity?
    var search = ""

    func keep(_ it: Numbered, _ rules: [String: RuleInfo]) -> Bool {
        if let s = severity, it.finding.severity != s { return false }
        guard !search.isEmpty else { return true }
        let f = it.finding
        let hay = [f.message, f.rule, Presenting.title(f.rule, rules), CaptureName(it.capture).short,
                   (f.elements ?? []).joined(separator: " ")].joined(separator: " ")
        return hay.localizedCaseInsensitiveContains(search)
    }
}
