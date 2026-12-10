// lens-devicehub: drives Xcode's Device Hub (the simulator's fold and rotate controls) through the Accessibility API.
// Compiled once by Lens (device/devicehub.py). Prints one JSON object.
//   lens-devicehub status            trusted, the Mac locked or not, Device Hub's pid and its buttons
//   lens-devicehub press <button>    presses a button by title ("Open", "Closed", "Rotate Right", …)
//   lens-devicehub select <device>   selects the device's row in Device Hub's sidebar ("iPhone Duo")
// macOS grants Accessibility to the app that started this process (Terminal, iTerm, Claude Code's binary), not to
// this tool: `status` says whether that grant is there.
import AppKit
import ApplicationServices

func attr(_ e: AXUIElement, _ n: String) -> CFTypeRef? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(e, n as CFString, &v) == .success ? v : nil
}
func text(_ e: AXUIElement, _ n: String) -> String { (attr(e, n) as? String) ?? "" }
func kids(_ e: AXUIElement) -> [AXUIElement] { (attr(e, kAXChildrenAttribute) as? [AXUIElement]) ?? [] }
func emit(_ o: [String: Any], code: Int32 = 0) -> Never {
    let d = try! JSONSerialization.data(withJSONObject: o, options: [.sortedKeys])
    FileHandle.standardOutput.write(d)
    exit(code)
}

let args = Array(CommandLine.arguments.dropFirst())
if args.first == "grant" {
    let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
    let ok = AXIsProcessTrustedWithOptions(opts)
    emit(["trusted": ok, "prompted": !ok])
}
let trusted = AXIsProcessTrusted()
let session = CGSessionCopyCurrentDictionary() as? [String: Any] ?? [:]
let locked = (session["CGSSessionScreenIsLocked"] as? Bool) ?? false
// Lens passes the pid it found with pgrep (Device Hub runs from inside Xcode.app and isn't always listed below)
let envPid = Int32(ProcessInfo.processInfo.environment["LENS_DH_PID"] ?? "") ?? 0
let hub = envPid > 0 ? nil : NSWorkspace.shared.runningApplications.first {
    $0.processIdentifier > 0 && !$0.isTerminated &&
        ($0.executableURL?.path.contains("DeviceHub.app/Contents/MacOS/") == true || $0.bundleIdentifier?.hasSuffix("DeviceHub") == true)
}
let pid: Int32 = envPid > 0 ? envPid : (hub?.processIdentifier ?? 0)
var base: [String: Any] = ["trusted": trusted, "locked": locked, "pid": Int(pid)]
guard pid > 0 else { emit(base.merging(["error": "Device Hub isn't running"]) { $1 }, code: 4) }
guard trusted else { emit(base.merging(["error": "not trusted for Accessibility"]) { $1 }, code: 4) }
guard !locked else { emit(base.merging(["error": "the Mac's screen is locked"]) { $1 }, code: 4) }

let root = AXUIElementCreateApplication(pid)
AXUIElementSetMessagingTimeout(root, 8)
AXUIElementSetAttributeValue(root, "AXManualAccessibility" as CFString, kCFBooleanTrue)
AXUIElementSetAttributeValue(root, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
Thread.sleep(forTimeInterval: 0.5)
let windows = (attr(root, kAXWindowsAttribute) as? [AXUIElement]) ?? []

var buttons: [(String, AXUIElement)] = []
func walk(_ e: AXUIElement, _ depth: Int) {
    if depth > 40 { return }
    let role = text(e, kAXRoleAttribute)
    if role == kAXButtonRole as String || role == "AXRadioButton" || role == "AXCheckBox" {
        let label = [text(e, kAXTitleAttribute), text(e, kAXDescriptionAttribute), text(e, "AXIdentifier")]
            .first { !$0.isEmpty } ?? ""
        if !label.isEmpty { buttons.append((label, e)) }
    }
    for k in kids(e) { walk(k, depth + 1) }
}
for w in windows { walk(w, 0) }
base["buttons"] = buttons.map(\.0)
base["windows"] = windows.count

switch args.first {
case "status", nil:
    emit(base)
case "press" where args.count == 2:
    guard let hit = buttons.first(where: { $0.0 == args[1] }) else {
        emit(base.merging(["error": "no button \"\(args[1])\""]) { $1 }, code: 3)
    }
    let r = AXUIElementPerformAction(hit.1, kAXPressAction as CFString).rawValue
    emit(base.merging(["pressed": args[1], "result": Int(r)]) { $1 }, code: r == 0 ? 0 : 1)
case "select" where args.count == 2:
    var rows: [AXUIElement] = []
    func find(_ e: AXUIElement, _ depth: Int, _ row: AXUIElement?) {
        if depth > 40 { return }
        let role = text(e, kAXRoleAttribute)
        let here = (role == "AXRow" || role == "AXCell" || role == "AXOutlineRow") ? e : row
        let words = [text(e, kAXValueAttribute), text(e, kAXTitleAttribute), text(e, kAXDescriptionAttribute)]
        if let here, words.contains(where: { $0.contains(args[1]) }) { rows.append(here) }
        for k in kids(e) { find(k, depth + 1, here) }
    }
    for w in windows { find(w, 0, nil) }
    guard let row = rows.first else { emit(base.merging(["error": "no row \"\(args[1])\""]) { $1 }, code: 3) }
    var selected = AXUIElementSetAttributeValue(row, kAXSelectedAttribute as CFString, kCFBooleanTrue).rawValue
    if selected != 0, let parent = attr(row, kAXParentAttribute) {
        // a list takes its selection as AXSelectedRows on the list itself
        selected = AXUIElementSetAttributeValue(parent as! AXUIElement, kAXSelectedRowsAttribute as CFString,
                                                [row] as CFArray).rawValue
    }
    let pressed = AXUIElementPerformAction(row, kAXPressAction as CFString).rawValue
    emit(base.merging(["selected": Int(selected), "pressed": Int(pressed)]) { $1 })
default:
    emit(["error": "usage: lens-devicehub status | grant | press <button> | select <device>"], code: 64)
}
