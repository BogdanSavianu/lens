import SwiftUI

/// The run's findings, grouped by problem in plain words, each with a crop pointing at the spot.
struct IssuesView: View {
    let store: ProjectStore
    let report: Report
    let filters: Filters
    let open: (Numbered) -> Void
    @State private var expanded: Set<String> = []

    private let limit = 6

    var body: some View {
        let items = Presenting.numbered(report.findings).filter { filters.keep($0, store.rules) }
        let sections = Presenting.sections(items)
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 30) {
                RunHeader(report: report)
                if report.findings.isEmpty {
                    ContentUnavailableView("Nothing to fix", systemImage: "checkmark.circle",
                                           description: Text("Every screen passed every rule."))
                } else if sections.isEmpty {
                    ContentUnavailableView.search(text: filters.search)
                }
                ForEach(sections) { section in
                    sectionView(section)
                }
            }
            .padding(28)
            .frame(maxWidth: 1240, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }

    private func sectionView(_ s: Presenting.Section) -> some View {
        let open = expanded.contains(s.rule)
        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Dot(color: s.severity.color)
                Text(Presenting.title(s.rule, store.rules)).font(.title3.weight(.semibold))
                Text("\(s.groups.count)").foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Text(s.rule).font(.caption.monospaced()).foregroundStyle(.tertiary)
            }
            if let why = store.rules[s.rule]?.why {
                Text(why).font(.callout).foregroundStyle(.secondary).frame(maxWidth: 780, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 520), spacing: 14)], spacing: 14) {
                ForEach(s.groups.prefix(open ? s.groups.count : limit)) { g in
                    IssueCard(store: store, report: report, group: g, open: self.open)
                }
            }
            if s.groups.count > limit {
                Button(open ? "Show fewer" : "Show all \(s.groups.count)") {
                    if open { expanded.remove(s.rule) } else { expanded.insert(s.rule) }
                }
                .controlSize(.small)
            }
        }
    }
}

struct RunHeader: View {
    let report: Report

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .firstTextBaseline, spacing: 22) {
                HStack(spacing: 10) {
                    Dot(color: report.verdict.color, size: 13)
                    Text(report.verdict.word).font(.system(size: 26, weight: .bold))
                }
                stat(report.counts.error, "must fix")
                stat(report.counts.warn, "to check")
                if report.counts.info > 0 { stat(report.counts.info, "notes") }
                stat(report.scenes.count, "screens")
                Spacer()
                if report.ignoredCount > 0 {
                    Text("\(report.ignoredCount) ignored by lens.yml").font(.callout).foregroundStyle(.secondary)
                }
            }
            let failed = report.scenes.filter { !$0.ok }
            if !failed.isEmpty {
                VStack(alignment: .leading, spacing: 3) {
                    Text("\(failed.count) screen\(failed.count == 1 ? "" : "s") couldn't be checked").bold()
                    ForEach(failed) { s in
                        Text("\(s.name.short): \(s.error?.message ?? "no reason given")")
                            .font(.callout).foregroundStyle(.secondary)
                    }
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(.orange.opacity(0.12), in: .rect(cornerRadius: 12))
            }
        }
    }

    private func stat(_ n: Int, _ label: String) -> some View {
        Text("**\(n)** \(label)").font(.title3).foregroundStyle(.secondary).monospacedDigit()
    }
}

struct IssueCard: View {
    let store: ProjectStore
    let report: Report
    let group: Presenting.Group
    let open: (Numbered) -> Void

    var body: some View {
        let it = group.lead, f = it.finding
        let scene = report.scenes.first { $0.id == it.capture }
        HStack(spacing: 0) {
            Group {
                if let box = f.rect, let scene {
                    CropView(image: Shots.image(store.shot(it.capture)), screen: scene.size, box: box, severity: f.severity)
                } else {
                    Rectangle().fill(.quaternary)
                }
            }
            .frame(width: 250)
            .contentShape(.rect)
            .onTapGesture { open(it) }

            VStack(alignment: .leading, spacing: 8) {
                Text(Presenting.subject(f)).font(.headline).fixedSize(horizontal: false, vertical: true)
                Text(f.message).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                ContrastSample(finding: f)
                if let h = f.hint {
                    Text(h).font(.caption).foregroundStyle(.tertiary).fixedSize(horizontal: false, vertical: true)
                }
                FlowLayout(spacing: 6) {
                    ForEach(group.captures) { x in
                        let more = group.items.count(where: { $0.capture == x.capture })
                        Button(CaptureName(x.capture).short + (more > 1 ? "  ×\(more)" : "")) { open(x) }
                            .buttonStyle(.bordered).controlSize(.small)
                            .help("Open this screen")
                    }
                }
                Spacer(minLength: 0)
                CopyForAgentButton(item: it, runPath: store.run?.path)
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(minHeight: 200)
        .background(.background, in: .rect(cornerRadius: 14))
        .clipShape(.rect(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(.separator))
        .shadow(color: .black.opacity(0.05), radius: 8, y: 3)
    }
}

/// Lays chips out in rows, wrapping when a row is full.
struct FlowLayout: Layout {
    var spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(proposal.width ?? .infinity, subviews)
        return CGSize(width: proposal.width ?? rows.map(\.width).max() ?? 0,
                      height: rows.map(\.height).reduce(0, +) + spacing * CGFloat(max(rows.count - 1, 0)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in arrange(bounds.width, subviews) {
            var x = bounds.minX
            for i in row.items {
                let s = subviews[i].sizeThatFits(.unspecified)
                subviews[i].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(s))
                x += s.width + spacing
            }
            y += row.height + spacing
        }
    }

    private struct Row { var items: [Int] = []; var width: CGFloat = 0; var height: CGFloat = 0 }

    private func arrange(_ width: CGFloat, _ subviews: Subviews) -> [Row] {
        var rows = [Row()]
        for i in subviews.indices {
            let s = subviews[i].sizeThatFits(.unspecified)
            if !rows[rows.count - 1].items.isEmpty && rows[rows.count - 1].width + spacing + s.width > width {
                rows.append(Row())
            }
            var r = rows[rows.count - 1]
            r.width += (r.items.isEmpty ? 0 : spacing) + s.width
            r.height = max(r.height, s.height)
            r.items.append(i)
            rows[rows.count - 1] = r
        }
        return rows
    }
}
