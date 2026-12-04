// swift-tools-version: 6.2
import PackageDescription

let package = Package(
    name: "HNPal",
    platforms: [.macOS(.v26), .iOS(.v26)],
    targets: [
        // Models and data access, shared with the iPhone app later.
        .target(name: "HNPalKit", resources: [.copy("Fixtures")]),
        // The macOS app: views only.
        .executableTarget(name: "HNPal", dependencies: ["HNPalKit"]),
        .testTarget(name: "HNPalKitTests", dependencies: ["HNPalKit"]),
    ]
)
