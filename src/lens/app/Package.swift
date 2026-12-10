// swift-tools-version: 6.2
// Lens's Mac app: the results of `lens run`, read from the run folders, with actions that call the lens CLI.
// Built and opened by `lens app` (src/lens/appbundle.py), which wraps the executable in Lens.app.
import PackageDescription

let package = Package(
    name: "LensApp",
    platforms: [.macOS(.v15)],
    targets: [
        .executableTarget(
            name: "LensApp",
            swiftSettings: [.defaultIsolation(MainActor.self)]
        ),
        .testTarget(name: "LensAppTests", dependencies: ["LensApp"],
                    swiftSettings: [.defaultIsolation(MainActor.self)]),
    ]
)
