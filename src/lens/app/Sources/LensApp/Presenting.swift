import CoreGraphics
import Foundation

/// How findings are named, grouped and framed for a person. Kept free of views so it can be tested.
enum Presenting {
    /// Each rule in plain words; a project's own rules fall back to their summary.
    static let titles: [String: String] = [
        "text.contrast": "Hard to read", "text.null": "Shows null or nan",
        "text.placeholder-dash": "A dash instead of a value", "text.label-not-drawn": "A label that isn't drawn", "text.unexposed": "Text VoiceOver can't reach",
        "text.truncated": "Text cut short", "text.repeated-number": "The same number twice",
        "layout.overlap": "Overlapping", "layout.clipped": "Off the edge of the screen",
        "layout.near-miss": "Nearly lined up", "touch.target": "Too small to tap",
    ]

    static func title(_ rule: String, _ rules: [String: RuleInfo]) -> String {
        titles[rule] ?? rules[rule]?.summary ?? rule
    }

    /// What the finding is about, as a person would name it: the element's label, else the text quoted in the message.
    static func subject(_ f: Finding) -> String {
        if f.rule == "text.placeholder-dash", let text = f.measured?["text"]?.string,
           let ctx = f.measured?["context"]?.string, !ctx.isEmpty {
            return "“\(text)” beside “\(ctx)”"
        }
        let el = f.elements?.first ?? ""
        let label = el.count > 1 && el.hasPrefix("\"") && el.hasSuffix("\"")      // an element known by its label
        if label { return "“\(el.dropFirst().dropLast())”" }
        // text findings are about the text, not the container holding it (steps.detail): the quoted text first
        if f.rule.hasPrefix("text."), let r = f.message.range(of: "\"[^\"]+\"", options: .regularExpression) {
            return "“\(f.message[r].dropFirst().dropLast())”"
        }
        if !el.isEmpty { return el }
        if let r = f.message.range(of: "\"[^\"]+\"", options: .regularExpression) {
            return "“\(f.message[r].dropFirst().dropLast())”"
        }
        return f.message
    }

    static func groupKey(_ f: Finding) -> String {
        f.rule + "|" + subject(f).lowercased().filter { $0.isLetter || $0.isNumber }
    }

    /// Every finding numbered within its capture.
    static func numbered(_ findings: [Finding]) -> [Numbered] {
        var next: [String: Int] = [:]
        return findings.map { f in
            let cap = f.scene ?? ""
            next[cap, default: 0] += 1
            return Numbered(capture: cap, n: next[cap]!, finding: f)
        }
    }

    struct Group: Identifiable {
        let items: [Numbered]       // the worst first
        var id: String { items[0].id }
        var lead: Numbered { items[0] }
        /// One item per capture (the worst there), for "where it appears".
        var captures: [Numbered] {
            var seen = Set<String>()
            return items.filter { seen.insert($0.capture).inserted }
        }
    }

    struct Section: Identifiable {
        let rule: String
        let groups: [Group]
        var id: String { rule }
        var severity: Severity { groups[0].lead.finding.severity }
    }

    /// The same problem on several captures (light and dark, two screens) becomes one group; groups sit under their
    /// rule, rules ordered by severity, then by how many groups they hold.
    static func sections(_ items: [Numbered]) -> [Section] {
        var groups: [String: [Numbered]] = [:], order: [String] = []
        for it in items {
            let k = groupKey(it.finding)
            if groups[k] == nil { order.append(k) }
            groups[k, default: []].append(it)
        }
        var byRule: [String: [Group]] = [:], ruleOrder: [String] = []
        for k in order {
            let g = groups[k]!.sorted {
                ($0.finding.severity, ratio($0.finding)) < ($1.finding.severity, ratio($1.finding))
            }
            let rule = g[0].finding.rule
            if byRule[rule] == nil { ruleOrder.append(rule) }
            byRule[rule, default: []].append(Group(items: g))
        }
        return ruleOrder.map { Section(rule: $0, groups: byRule[$0]!) }
            .sorted { ($0.severity, -$0.groups.count) < ($1.severity, -$1.groups.count) }
    }

    private static func ratio(_ f: Finding) -> Double { f.measured?["ratio"]?.number ?? 99 }

    /// The part of a screenshot (in points) to show in a frame of `frame` points so the box is easy to see: zoomed
    /// until the box takes about half the frame (at most 3.2×), never so little that the frame shows past the
    /// screenshot's edge, and kept inside the screenshot.
    static func cropScale(screen: CGSize, box: CGRect, frame: CGSize) -> (scale: CGFloat, origin: CGPoint) {
        var z = min(frame.width * 0.5 / max(box.width, 6), frame.height * 0.45 / max(box.height, 6), 3.2)
        z = max(z, frame.width / screen.width, frame.height / screen.height)
        // max(0, …) on the far limit too: zoomed out to the frame, rounding leaves it a hair below zero
        let ox = min(max(box.midX * z - frame.width / 2, 0), max(screen.width * z - frame.width, 0))
        let oy = min(max(box.midY * z - frame.height / 2, 0), max(screen.height * z - frame.height, 0))
        return (z, CGPoint(x: ox, y: oy))
    }

    /// Everything an agent needs to act on a finding, as text to paste.
    static func agentText(_ it: Numbered, runPath: String?) -> String {
        let f = it.finding, n = CaptureName(it.capture)
        var lines = ["Lens \(f.rule) (\(f.severity.rawValue)) on \(it.capture)", f.message]
        if let h = f.hint { lines.append("hint: \(h)") }
        var whereLine = "where: box \(f.box.map { "\($0)" } ?? "none") pt"
        if let e = f.elements, !e.isEmpty { whereLine += ", elements \(e.joined(separator: ", "))" }
        lines.append(whereLine)
        if let m = f.measured, let d = try? JSONEncoder().encode(m), let s = String(data: d, encoding: .utf8) {
            lines.append("measured: \(s)")
        }
        if let p = runPath { lines.append("screenshot: \(p)/\(it.capture)/annotated.png") }
        lines.append("check again: lens run --scene \(n.scene) --look \(n.look) --screen \(n.screen)")
        return lines.joined(separator: "\n")
    }
}

/// Orders by severity, then by a number (a contrast ratio: lowest first; a negative count: most first).
private func < (a: (Severity, Double), b: (Severity, Double)) -> Bool { a.0 != b.0 ? a.0 < b.0 : a.1 < b.1 }
private func < (a: (Severity, Int), b: (Severity, Int)) -> Bool { a.0 != b.0 ? a.0 < b.0 : a.1 < b.1 }
