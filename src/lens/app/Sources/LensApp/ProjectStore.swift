import AppKit
import Foundation
import Observation

/// One Lens project: its runs, the open run's report, and the lens CLI to act on it.
@Observable
final class ProjectStore {
    let config: URL           // the project's lens.yml
    let lens: [String]        // how to call the CLI, e.g. ["/Users/…/.local/bin/lens"]
    var name: String { config.deletingLastPathComponent().lastPathComponent }

    var runs: [RunSummary] = []
    var selectedRun: RunSummary.ID?
    var report: Report?
    var rules: [String: RuleInfo] = [:]
    var problem: String?
    var activity: Activity?

    struct Activity { var title: String; var lines: [String] = []; var finished = false; var exit: Int32 = 0 }

    init(config: URL, lens: [String]) {
        self.config = config
        self.lens = lens
    }

    var run: RunSummary? { runs.first { $0.id == selectedRun } }
    var runURL: URL? { run.map { URL(fileURLWithPath: $0.path) } }

    func load() async {
        do {
            let data = try await Self.cli(lens + ["runs", "--json", "--limit", "50", "--config", config.path])
            runs = try JSONDecoder().decode([RunSummary].self, from: data)
            let ruleList = try JSONDecoder().decode([RuleInfo].self,
                                                    from: try await Self.cli(lens + ["rules", "--json", "--config", config.path]))
            rules = Dictionary(uniqueKeysWithValues: ruleList.map { ($0.id, $0) })
            if selectedRun == nil || !runs.contains(where: { $0.id == selectedRun }) { selectedRun = runs.first?.id }
            await openRun()
            problem = nil
        } catch {
            problem = "\(error.localizedDescription)"
        }
    }

    func openRun() async {
        guard let url = runURL else { report = nil; return }
        do {
            report = try JSONDecoder().decode(Report.self, from: Data(contentsOf: url.appending(path: "run.json")))
        } catch {
            report = nil
            problem = "Couldn't read \(url.lastPathComponent): \(error.localizedDescription)"
        }
    }

    func capture(_ id: String) -> CaptureFindings? {
        guard let url = runURL?.appending(path: id).appending(path: "findings.json"),
              let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(CaptureFindings.self, from: data)
    }

    func shot(_ capture: String) -> URL? { runURL?.appending(path: capture).appending(path: "shot.png") }

    /// Every element's frame (points) from the capture's accessibility tree, for the "Element frames" overlay.
    func elements(_ capture: String) -> [CGRect]? {
        guard let url = runURL?.appending(path: capture).appending(path: "tree.json"),
              let data = try? Data(contentsOf: url),
              let roots = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else { return nil }
        var out: [CGRect] = []
        func walk(_ n: [String: Any]) {
            if let f = n["frame"] as? [String: Double], (n["type"] as? String) != "Application",
               let w = f["width"], let h = f["height"], w > 0, h > 0 {
                out.append(CGRect(x: f["x"] ?? 0, y: f["y"] ?? 0, width: w, height: h))
            }
            (n["children"] as? [[String: Any]])?.forEach(walk)
        }
        roots.forEach(walk)
        return out
    }

    /// Runs a lens command, showing its progress lines, then reloads.
    func perform(_ title: String, _ args: [String]) {
        guard activity == nil || activity?.finished == true else { return }
        activity = Activity(title: title)
        Task {
            let exit = await Self.stream(lens + args + ["--config", config.path, "--text"]) { [weak self] line in
                self?.activity?.lines.append(line)
            }
            activity?.finished = true
            activity?.exit = exit
            selectedRun = nil
            await load()
        }
    }

    func reveal() { if let u = runURL { NSWorkspace.shared.activateFileViewerSelecting([u]) } }

    // MARK: the CLI

    enum CLIError: LocalizedError {
        case failed(String)
        var errorDescription: String? { if case .failed(let s) = self { s } else { nil } }
    }

    /// Runs the CLI and returns its stdout (JSON).
    @concurrent nonisolated static func cli(_ args: [String]) async throws -> Data {
        let p = Process(), out = Pipe(), err = Pipe()
        p.executableURL = URL(fileURLWithPath: args[0])
        p.arguments = Array(args.dropFirst())
        p.standardOutput = out
        p.standardError = err
        try p.run()
        let data = out.fileHandleForReading.readDataToEndOfFile()
        let errData = err.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        if p.terminationStatus != 0 && data.isEmpty {
            throw CLIError.failed(String(data: errData, encoding: .utf8) ?? "lens exited \(p.terminationStatus)")
        }
        return data
    }

    /// Runs the CLI, calling `line` with each line it prints (progress on stderr, the summary on stdout).
    nonisolated static func stream(_ args: [String], line: @escaping @MainActor (String) -> Void) async -> Int32 {
        await withCheckedContinuation { done in
            let p = Process(), pipe = Pipe()
            p.executableURL = URL(fileURLWithPath: args[0])
            p.arguments = Array(args.dropFirst())
            p.standardOutput = pipe
            p.standardError = pipe
            pipe.fileHandleForReading.readabilityHandler = { h in
                let text = String(data: h.availableData, encoding: .utf8) ?? ""
                for l in text.split(separator: "\n") { let s = String(l); Task { @MainActor in line(s) } }
            }
            p.terminationHandler = { p in
                pipe.fileHandleForReading.readabilityHandler = nil
                done.resume(returning: p.terminationStatus)
            }
            do { try p.run() } catch {
                Task { @MainActor in line("couldn't start lens: \(error.localizedDescription)") }
                done.resume(returning: 127)
            }
        }
    }
}

/// Screenshots, decoded once.
enum Shots {
    private static var cache: [URL: NSImage] = [:]
    static func image(_ url: URL?) -> NSImage? {
        guard let url else { return nil }
        if let i = cache[url] { return i }
        let i = NSImage(contentsOf: url)
        cache[url] = i
        return i
    }
}
