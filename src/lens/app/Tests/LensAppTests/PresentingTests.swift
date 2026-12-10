import CoreGraphics
import Foundation
import Testing
@testable import LensApp

private func finding(_ rule: String, _ sev: Severity, _ msg: String, scene: String, elements: [String]? = nil,
                     ratio: Double? = nil, box: [Double]? = [10, 10, 40, 12]) -> Finding {
    Finding(scene: scene, rule: rule, severity: sev, message: msg, box: box, elements: elements,
            measured: ratio.map { ["ratio": .number($0)] }, hint: nil)
}

@Test func sameProblemOnTwoLooksIsOneGroupWorstFirst() {
    let fs = [
        finding("text.contrast", .error, "\"OUTDOOR RUN\" is 1.9:1", scene: "workout--light--closed", ratio: 1.9),
        finding("text.contrast", .error, "\"OUTDOOR RUN\" is 1.6:1", scene: "workout--dark--closed", ratio: 1.6),
        finding("touch.target", .warn, "workout.delete is 26 × 36 pt", scene: "workout--light--closed",
                elements: ["workout.delete"]),
    ]
    let sections = Presenting.sections(Presenting.numbered(fs))
    #expect(sections.map(\.rule) == ["text.contrast", "touch.target"])
    #expect(sections[0].groups.count == 1)
    #expect(sections[0].groups[0].items.map(\.capture) == ["workout--dark--closed", "workout--light--closed"])
}

@Test func findingsAreNumberedWithinTheirCapture() {
    let fs = [finding("a", .warn, "x", scene: "one"), finding("a", .warn, "y", scene: "two"), finding("a", .warn, "z", scene: "one")]
    #expect(Presenting.numbered(fs).map(\.n) == [1, 1, 2])
}

@Test func subjectPrefersTheElementsLabelOverTheOCRText() {
    let f = finding("text.contrast", .error, "\"DONT TALK TO ME UNTILIVE\" is 1.99:1", scene: "today--light--closed",
                    elements: ["\"DON'T TALK TO ME UNTIL I'VE\""])
    #expect(Presenting.subject(f) == "“DON'T TALK TO ME UNTIL I'VE”")
}

@Test func cropKeepsTheBoxInViewAndNeverShowsPastTheScreenshot() {
    let screen = CGSize(width: 466, height: 678), frame = CGSize(width: 250, height: 200)
    for box in [CGRect(x: 0, y: 0, width: 20, height: 10), CGRect(x: 440, y: 660, width: 20, height: 12),
                CGRect(x: 10, y: 50, width: 440, height: 20), CGRect(x: 200, y: 300, width: 8, height: 8)] {
        let (z, o) = Presenting.cropScale(screen: screen, box: box, frame: frame)
        #expect(o.x >= 0 && o.y >= 0)
        #expect(o.x + frame.width <= screen.width * z + 0.001 && o.y + frame.height <= screen.height * z + 0.001)
        let shown = CGRect(x: o.x / z, y: o.y / z, width: frame.width / z, height: frame.height / z)
        #expect(shown.intersects(box))
        if box.width * z <= frame.width { #expect(shown.minX <= box.minX + 0.001 && shown.maxX >= box.maxX - 0.001) }
    }
}
