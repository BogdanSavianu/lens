import SwiftUI

/// One capture: the screenshot with the chosen finding spotlit (zoomable), and its findings beside it.
struct ScreenView: View {
    let store: ProjectStore
    let capture: String
    @State var selected: Int?
    @State private var zoom: CGFloat = 1
    @State private var showFrames = false
    @State private var data: CaptureFindings?

    var body: some View {
        let name = CaptureName(capture)
        let items = (data?.findings ?? []).enumerated().map { Numbered(capture: capture, n: $0.offset + 1, finding: $0.element) }
        HStack(alignment: .top, spacing: 0) {
            stage(items)
                .frame(minWidth: 320, maxWidth: .infinity)   // the screenshot gets the room; a sideways one needs it
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(alignment: .firstTextBaseline, spacing: 10) {
                            Text(name.title).font(.system(size: 22, weight: .bold))
                            Text(name.place).foregroundStyle(.secondary)
                        }
                        if let d = data {
                            Text("\(Int(d.size_pt[0])) × \(Int(d.size_pt[1])) pt · \(d.measured?["elements"] ?? 0) elements · \(d.measured?["ocr_texts"] ?? 0) texts read")
                                .font(.caption).foregroundStyle(.secondary)
                            Text("lens run --scene \(name.scene) --look \(name.look) --screen \(name.screen)")
                                .font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
                                .padding(.bottom, 10)
                        }
                        if items.isEmpty && data != nil {
                            ContentUnavailableView("Nothing to fix here", systemImage: "checkmark.circle",
                                                   description: Text("This screen passed every rule."))
                        }
                        ForEach(items) { it in
                            FindingRow(store: store, item: it, screen: screenSize, selected: it.n == selected)
                                .id(it.n)
                                .onTapGesture { selected = it.n }
                        }
                        if let ignored = data?.ignored, !ignored.isEmpty {
                            DisclosureGroup("\(ignored.count) ignored by lens.yml") {
                                ForEach(Array(ignored.enumerated()), id: \.offset) { _, f in
                                    Text("\(f.rule): \(f.message)").font(.caption).foregroundStyle(.secondary)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                            }
                            .font(.callout).padding(.top, 6)
                        }
                    }
                    .padding(24)
                }
                .onChange(of: selected) { _, n in withAnimation { proxy.scrollTo(n, anchor: .center) } }
            }
            .frame(minWidth: 380, idealWidth: 520, maxWidth: 600)
        }
        .navigationTitle(name.short)
        .task(id: capture) {
            data = store.capture(capture)
            if selected == nil, !(data?.findings.isEmpty ?? true) { selected = 1 }
        }
        .onKeyPress(.downArrow) { step(1, items.count) }
        .onKeyPress(.upArrow) { step(-1, items.count) }
        .focusable()
        .focusEffectDisabled()
    }

    private var screenSize: CGSize {
        guard let s = data?.size_pt, s.count == 2 else { return CGSize(width: 1, height: 1) }
        return CGSize(width: s[0], height: s[1])
    }

    private func step(_ d: Int, _ count: Int) -> KeyPress.Result {
        guard count > 0 else { return .ignored }
        selected = min(max((selected ?? 0) + d, 1), count)
        return .handled
    }

    private func stage(_ items: [Numbered]) -> some View {
        VStack(spacing: 10) {
            GeometryReader { geo in
                let fit = min(geo.size.width / screenSize.width, geo.size.height / screenSize.height)
                let w = screenSize.width * fit * zoom, h = screenSize.height * fit * zoom
                ScrollView([.horizontal, .vertical]) {
                    ZStack(alignment: .topLeading) {
                        if let image = Shots.image(store.shot(capture)) {
                            Image(nsImage: image).resizable().frame(width: w, height: h)
                        }
                        Canvas { ctx, size in
                            let k = size.width / screenSize.width
                            let rect = { (r: CGRect) in CGRect(x: r.minX * k - 4, y: r.minY * k - 4,
                                                               width: r.width * k + 8, height: r.height * k + 8) }
                            if showFrames, let tree = store.elements(capture) {
                                for e in tree { ctx.stroke(Path(rect(e).insetBy(dx: 4, dy: 4)), with: .color(.cyan.opacity(0.7)), lineWidth: 1) }
                            }
                            if let sel = items.first(where: { $0.n == selected }), let r = sel.finding.rect {
                                var dim = Path(CGRect(origin: .zero, size: size))
                                dim.addPath(Path(roundedRect: rect(r), cornerRadius: 5))
                                ctx.fill(dim, with: .color(.black.opacity(0.5)), style: FillStyle(eoFill: true))
                            }
                            for it in items {
                                guard let r = it.finding.rect else { continue }
                                ctx.stroke(Path(roundedRect: rect(r), cornerRadius: 5),
                                           with: .color(it.finding.severity.color.opacity(it.n == selected || selected == nil ? 1 : 0.35)),
                                           lineWidth: it.n == selected ? 2.5 : 1.5)
                            }
                        }
                        .frame(width: w, height: h)
                        .allowsHitTesting(false)
                        ForEach(items) { it in
                            if let r = it.finding.rect {
                                Pin(n: it.n, severity: it.finding.severity, dimmed: selected != nil && it.n != selected)
                                    .position(x: min(max(r.maxX / screenSize.width * w, 10), w - 10),
                                              y: min(max(r.minY / screenSize.height * h, 10), h - 10))
                                    .onTapGesture { selected = it.n }
                            }
                        }
                    }
                    .frame(width: w, height: h)
                    .clipShape(.rect(cornerRadius: 12 * min(zoom, 1)))
                    .frame(minWidth: geo.size.width, minHeight: geo.size.height)
                }
                .gesture(MagnifyGesture().onChanged { zoom = min(max($0.magnification, 1), 4) })
            }
            HStack {
                Button("", systemImage: "minus.magnifyingglass") { zoom = max(zoom / 1.5, 1) }.disabled(zoom <= 1)
                Button("", systemImage: "plus.magnifyingglass") { zoom = min(zoom * 1.5, 4) }.disabled(zoom >= 4)
                Text("\(Int(zoom * 100)) %").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Toggle("Element frames", isOn: $showFrames).toggleStyle(.checkbox).font(.caption)
            }
            .buttonStyle(.borderless)
        }
        .padding(18)
    }
}

struct FindingRow: View {
    let store: ProjectStore
    let item: Numbered
    let screen: CGSize
    let selected: Bool

    var body: some View {
        let f = item.finding
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Text("\(item.n)").font(.caption).foregroundStyle(.secondary).monospacedDigit().frame(width: 18, alignment: .leading)
                Dot(color: f.severity.color)
                Text(Presenting.title(f.rule, store.rules)).fontWeight(.semibold)
                if !selected {
                    Text(Presenting.subject(f)).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if selected {
                    Text("\(f.severity.label) · \(f.rule)").font(.caption).foregroundStyle(.secondary)
                }
            }
            if selected {
                VStack(alignment: .leading, spacing: 10) {
                    Text(Presenting.subject(f)).font(.headline)
                    Text(f.message).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    ContrastSample(finding: f)
                    if let r = f.rect {
                        CropView(image: Shots.image(store.shot(item.capture)), screen: screen, box: r, severity: f.severity)
                            .frame(height: 200).clipShape(.rect(cornerRadius: 10))
                    }
                    if let h = f.hint { Text(h).font(.caption).foregroundStyle(.secondary) }
                    if let why = store.rules[f.rule]?.why {
                        DisclosureGroup("Why this matters") {
                            Text(why).font(.caption).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading)
                        }.font(.caption)
                    }
                    if let m = f.measured, let d = try? JSONEncoder.pretty.encode(m), let s = String(data: d, encoding: .utf8) {
                        DisclosureGroup("Measured") {
                            Text(s).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }.font(.caption)
                    }
                    CopyForAgentButton(item: item, runPath: store.run?.path)
                }
                .padding(.leading, 28)
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 11)
        .background(.background, in: .rect(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(selected ? Color.primary : Color(nsColor: .separatorColor)))
        .contentShape(.rect)
    }
}

extension JSONEncoder {
    static let pretty: JSONEncoder = { let e = JSONEncoder(); e.outputFormatting = [.prettyPrinted, .sortedKeys]; return e }()
}
