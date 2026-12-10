import SwiftUI

/// Every screenshot of the run, with numbered pins on its findings.
struct ScreensView: View {
    let store: ProjectStore
    let report: Report
    let filters: Filters
    let open: (String, Int?) -> Void

    var body: some View {
        let all = Presenting.numbered(report.findings)
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                RunHeader(report: report)
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 200, maximum: 280), spacing: 22)], alignment: .leading,
                          spacing: 26) {
                    ForEach(report.scenes) { scene in
                        let mine = all.filter { $0.capture == scene.id }
                        ScreenTile(store: store, scene: scene, findings: mine.filter { filters.keep($0, store.rules) },
                                   total: mine.count)
                            .onTapGesture { if scene.ok { open(scene.id, nil) } }
                    }
                }
            }
            .padding(28)
            .frame(maxWidth: 1240, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }
}

struct ScreenTile: View {
    let store: ProjectStore
    let scene: SceneEntry
    let findings: [Numbered]
    let total: Int
    @State private var hovering = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Group {
                if scene.ok, let image = Shots.image(store.shot(scene.id)) {
                    Image(nsImage: image).resizable().aspectRatio(contentMode: .fit)
                        .overlay { GeometryReader { geo in pins(in: geo.size) } }
                } else {
                    Text("Couldn't be checked\n\(scene.error?.message ?? "")")
                        .font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center).padding()
                        .frame(maxWidth: .infinity).aspectRatio(scene.size.width / scene.size.height, contentMode: .fit)
                        .background(.quaternary)
                }
            }
            .clipShape(.rect(cornerRadius: 14))
            .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(hovering ? Color.primary : Color(nsColor: .separatorColor),
                                                                    lineWidth: hovering ? 2 : 1))
            .shadow(color: .black.opacity(0.06), radius: 8, y: 3)
            .onHover { hovering = $0 && scene.ok }

            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 1) {
                    Text(scene.name.title).font(.headline)
                    Text(scene.name.place).font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                if total == 0 && scene.ok {
                    Label("clear", systemImage: "checkmark").font(.caption).foregroundStyle(.green)
                } else {
                    HStack(spacing: 8) {
                        ForEach(Severity.allCases, id: \.self) { s in
                            let n = findings.filter { $0.finding.severity == s }.count
                            if n > 0 { HStack(spacing: 4) { Dot(color: s.color, size: 7); Text("\(n)") }.font(.caption).monospacedDigit() }
                        }
                    }
                }
            }
        }
        .contentShape(.rect)
    }

    private func pins(in size: CGSize) -> some View {
        ZStack(alignment: .topLeading) {
            ForEach(findings) { it in
                if let r = it.finding.rect {
                    Pin(n: it.n, severity: it.finding.severity)
                        .position(x: r.midX / scene.size.width * size.width, y: r.midY / scene.size.height * size.height)
                }
            }
        }
        .frame(width: size.width, height: size.height)
    }
}

struct Pin: View {
    let n: Int
    let severity: Severity
    var dimmed = false

    var body: some View {
        Text("\(n)").font(.system(size: 10.5, weight: .bold)).monospacedDigit().foregroundStyle(.white)
            .padding(.horizontal, 4).frame(minWidth: 18, minHeight: 18)
            .background(severity.color, in: .capsule)
            .overlay(Capsule().strokeBorder(.white, lineWidth: 2))
            .shadow(color: .black.opacity(0.35), radius: 2, y: 1)
            .opacity(dimmed ? 0.5 : 1)
    }
}
