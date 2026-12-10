import AppKit
import SwiftUI

/// `lens app` opens this with `--config <lens.yml> --lens <path to the lens CLI>`.
@main
struct LensApp: App {
    @NSApplicationDelegateAdaptor private var delegate: AppDelegate
    @State private var store: ProjectStore? = Launch.store()

    var body: some Scene {
        WindowGroup {
            if let store {
                ContentView(store: store)
                    .frame(minWidth: 900, minHeight: 600)
            } else {
                ContentUnavailableView("Open Lens from a project", systemImage: "scope",
                                       description: Text("Run `lens app` in a folder with a lens.yml."))
                    .frame(minWidth: 600, minHeight: 400)
            }
        }
        .windowToolbarStyle(.unified)
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)     // a plain executable wrapped in a bundle still gets a Dock icon
        NSApp.activate()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

enum Launch {
    static func value(_ flag: String) -> String? {
        let args = CommandLine.arguments
        return args.firstIndex(of: flag).flatMap { args.indices.contains($0 + 1) ? args[$0 + 1] : nil }
    }

    static func store() -> ProjectStore? {
        guard let config = value("--config") else { return nil }
        let lens = value("--lens") ?? "/usr/bin/env"
        return ProjectStore(config: URL(fileURLWithPath: config), lens: lens == "/usr/bin/env" ? [lens, "lens"] : [lens])
    }
}

enum Tab: String, CaseIterable { case issues = "Issues", screens = "Screens" }

struct ScreenRef: Hashable { let capture: String; let n: Int? }

struct ContentView: View {
    @Bindable var store: ProjectStore
    @State private var tab: Tab = .issues
    @State private var path: [ScreenRef] = []
    @State private var filters = Filters()

    var body: some View {
        NavigationSplitView {
            List(store.runs, selection: $store.selectedRun) { run in
                RunRow(run: run).tag(run.id)
            }
            .navigationSplitViewColumnWidth(min: 200, ideal: 230)
            .overlay {
                if store.runs.isEmpty && store.problem == nil {
                    ContentUnavailableView("No runs yet", systemImage: "camera.viewfinder",
                                           description: Text("Press Run to capture and check every screen."))
                }
            }
        } detail: {
            NavigationStack(path: $path) {
                Group {
                    if let problem = store.problem {
                        ContentUnavailableView("Couldn't load", systemImage: "exclamationmark.triangle", description: Text(problem))
                    } else if let report = store.report {
                        switch tab {
                        case .issues: IssuesView(store: store, report: report, filters: filters) { path.append(ScreenRef(capture: $0.capture, n: $0.n)) }
                        case .screens: ScreensView(store: store, report: report, filters: filters) { path.append(ScreenRef(capture: $0, n: $1)) }
                        }
                    } else {
                        ProgressView()
                    }
                }
                .navigationDestination(for: ScreenRef.self) { ref in
                    ScreenView(store: store, capture: ref.capture, selected: ref.n)
                }
            }
            .searchable(text: $filters.search, prompt: "Text, screen or rule")
        }
        .navigationTitle(store.name)
        .navigationSubtitle(store.run.map { Stamp.text($0.run) } ?? "")
        .toolbar {
            ToolbarItem(placement: .principal) {
                Picker("View", selection: $tab) { ForEach(Tab.allCases, id: \.self) { Text($0.rawValue) } }
                    .pickerStyle(.segmented).frame(width: 180)
                    .disabled(!path.isEmpty)
            }
            ToolbarItemGroup {
                Menu {
                    Picker("Show", selection: $filters.severity) {
                        Text("Everything").tag(Severity?.none)
                        ForEach(Severity.allCases, id: \.self) { Text($0.label).tag(Severity?.some($0)) }
                    }
                    .pickerStyle(.inline)
                } label: {
                    Label("Filter", systemImage: filters.severity == nil ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill")
                }
                Button("Re-judge", systemImage: "arrow.clockwise") {
                    if let run = store.run { store.perform("Re-judging \(Stamp.text(run.run))", ["judge", run.run]) }
                }
                .help("Run the rules again on this run's screenshots (no simulator)")
                .disabled(store.run == nil)
                Button("Show in Finder", systemImage: "folder") { store.reveal() }.disabled(store.run == nil)
                Button("Run", systemImage: "play.fill") { store.perform("Capturing every screen", ["run"]) }
                    .help("lens run: capture and check every scene in lens.yml (takes minutes)")
            }
        }
        .sheet(isPresented: Binding(get: { store.activity != nil }, set: { if !$0 { store.activity = nil } })) {
            ActivitySheet(store: store)
        }
        .task {
            await store.load()
            // `--tab screens` and `--open <capture>`: reach a view by launch argument (checks, screenshots)
            if Launch.value("--tab") == "screens" { tab = .screens }
            if let cap = Launch.value("--open") { path = [ScreenRef(capture: cap, n: Launch.value("--finding").flatMap(Int.init))] }
        }
        .onChange(of: store.selectedRun) { old, _ in
            // the first selection comes from loading, not from a person switching runs: keep where we are
            guard old != nil else { return }
            path = []
            Task { await store.openRun() }
        }
    }
}

struct RunRow: View {
    let run: RunSummary

    var body: some View {
        HStack(alignment: .top, spacing: 9) {
            Dot(color: run.verdict.color, size: 8).padding(.top, 5)
            VStack(alignment: .leading, spacing: 2) {
                Text(Stamp.text(run.run)).fontWeight(.medium)
                HStack(spacing: 8) {
                    Text("\(run.scenes) screens")
                    if run.counts.error > 0 { HStack(spacing: 3) { Dot(color: .red, size: 6); Text("\(run.counts.error)") } }
                    if run.counts.warn > 0 { HStack(spacing: 3) { Dot(color: .orange, size: 6); Text("\(run.counts.warn)") } }
                }
                .font(.caption).foregroundStyle(.secondary).monospacedDigit()
            }
        }
        .padding(.vertical, 3)
    }
}

struct ActivitySheet: View {
    let store: ProjectStore

    var body: some View {
        let a = store.activity
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                if a?.finished == true {
                    Image(systemName: a?.exit == 0 || a?.exit == 1 ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                        .foregroundStyle(a?.exit == 0 || a?.exit == 1 ? .green : .orange)
                } else {
                    ProgressView().controlSize(.small)
                }
                Text(a?.title ?? "").font(.headline)
            }
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(Array((a?.lines ?? []).enumerated()), id: \.offset) { i, line in
                            Text(line).font(.caption.monospaced()).foregroundStyle(.secondary).id(i)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .onChange(of: a?.lines.count) { _, n in if let n { proxy.scrollTo(n - 1, anchor: .bottom) } }
            }
            .frame(height: 260)
            .padding(10)
            .background(.quaternary.opacity(0.5), in: .rect(cornerRadius: 8))
            HStack {
                Spacer()
                Button(a?.finished == true ? "Done" : "Hide") { store.activity = nil }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 560)
    }
}

enum Stamp {
    /// "20261211-000810" → "Today, 00:08" or "11 Dec, 00:08"
    static func text(_ run: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")   // a fixed format parses only with a fixed locale
        f.dateFormat = "yyyyMMdd-HHmmss"
        guard let d = f.date(from: String(run.prefix(15))) else { return run }
        let time = d.formatted(date: .omitted, time: .shortened)
        return Calendar.current.isDateInToday(d) ? "Today, \(time)" : "\(d.formatted(.dateTime.day().month())), \(time)"
    }
}
