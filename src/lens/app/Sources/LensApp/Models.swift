import Foundation

/// The run folders' JSON, as `lens run` writes it (`lens schema report`).
enum Severity: String, Codable, CaseIterable, Comparable {
    case error, warn, info

    var order: Int { switch self { case .error: 0; case .warn: 1; case .info: 2 } }
    var label: String { switch self { case .error: "Must fix"; case .warn: "Should check"; case .info: "Note" } }
    static func < (a: Severity, b: Severity) -> Bool { a.order < b.order }
}

struct Counts: Codable, Hashable {
    var error = 0, warn = 0, info = 0
    subscript(_ s: Severity) -> Int { switch s { case .error: error; case .warn: warn; case .info: info } }
}

enum Verdict: String, Codable {
    case pass, fail, cannotJudge = "cannot-judge"
    var word: String { switch self { case .pass: "Passed"; case .fail: "Failed"; case .cannotJudge: "Incomplete" } }
}

struct RunSummary: Codable, Identifiable, Hashable {
    let run: String
    let verdict: Verdict
    let counts: Counts
    let scenes: Int
    let path: String
    var id: String { run }
}

struct Message: Codable, Hashable { let message: String? }

struct SceneEntry: Codable, Identifiable, Hashable {
    let id: String
    let ok: Bool
    let size_pt: [Double]?
    let error: Message?

    var size: CGSize { CGSize(width: size_pt?.first ?? 1, height: size_pt?.last ?? 1) }
    var name: CaptureName { CaptureName(id) }
}

/// "today--light--closed" → scene, look, screen
struct CaptureName: Hashable {
    let scene: String, look: String, screen: String
    init(_ id: String) {
        let p = id.components(separatedBy: "--")
        scene = p.first ?? id
        look = p.count > 1 ? p[1] : ""
        screen = p.count > 2 ? p[2] : "main"
    }
    var title: String { scene.replacingOccurrences(of: "-", with: " ").capitalizedFirst }
    var place: String { [look, screen].filter { !$0.isEmpty }.joined(separator: " · ") }
    var short: String {
        "\(title) · \(look)" + (screen == "closed" || screen == "main" ? "" : " · \(screen)")
    }
}

enum JSONValue: Codable, Hashable {
    case number(Double), string(String), bool(Bool), array([JSONValue]), object([String: JSONValue]), null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .number(let n): try c.encode(n)
        case .string(let s): try c.encode(s)
        case .bool(let b): try c.encode(b)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        case .null: try c.encodeNil()
        }
    }

    var number: Double? { if case .number(let n) = self { n } else { nil } }
    var string: String? { if case .string(let s) = self { s } else { nil } }
    var numbers: [Double]? { if case .array(let a) = self { a.compactMap(\.number) } else { nil } }
}

struct Finding: Codable, Hashable {
    var scene: String?
    let rule: String
    let severity: Severity
    let message: String
    let box: [Double]?
    let elements: [String]?
    let measured: [String: JSONValue]?
    let hint: String?

    var rect: CGRect? {
        guard let b = box, b.count == 4 else { return nil }
        return CGRect(x: b[0], y: b[1], width: b[2], height: b[3])
    }
}

struct Report: Codable {
    let run: String
    let verdict: Verdict
    let path: String?
    let counts: Counts
    let scenes: [SceneEntry]
    let findings: [Finding]
    let ignoredCount: Int

    enum CodingKeys: String, CodingKey { case run, verdict, path, counts, scenes, findings, ignored }

    init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        run = try c.decode(String.self, forKey: .run)
        verdict = try c.decode(Verdict.self, forKey: .verdict)
        path = try c.decodeIfPresent(String.self, forKey: .path)
        counts = try c.decode(Counts.self, forKey: .counts)
        scenes = try c.decode([SceneEntry].self, forKey: .scenes)
        findings = try c.decode([Finding].self, forKey: .findings)
        ignoredCount = (try? c.decodeIfPresent(Int.self, forKey: .ignored)) ?? 0
    }

    func encode(to e: Encoder) throws {}
}

/// One capture's findings.json.
struct CaptureFindings: Codable {
    let findings: [Finding]
    let ignored: [Finding]?
    let size_pt: [Double]
    let measured: [String: Int]?
}

struct RuleInfo: Codable, Hashable {
    let id: String
    let severity: Severity
    let summary: String
    let why: String
}

/// A finding numbered within its capture, the way annotated.png and the screen view number it.
struct Numbered: Identifiable, Hashable {
    let capture: String
    let n: Int
    let finding: Finding
    var id: String { "\(capture)#\(n)" }
}

extension String {
    var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }
}

/// `lens compare <run> --json`: what changed since the last run that captured any of the same screens.
struct Comparison: Decodable {
    struct Item: Decodable, Identifiable, Hashable {
        let id: String, title: String, rule: String, subject: String, severity: Severity
        let places: [String]
        enum CodingKeys: String, CodingKey { case id, title, rule, subject, severity, places = "where" }
        var key: String { rule + "|" + subject }
    }
    struct Picked: Decodable { let total: Int; let fixed: [String]; let still: [String]; let not_checked_again: [String] }
    let old: String
    let fixed: [Item]
    let new_issues: [Item]
    let still: [Item]
    let not_checked_again: [Item]
    let picked: Picked?
}
