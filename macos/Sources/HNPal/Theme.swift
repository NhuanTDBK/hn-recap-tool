import AppKit
import SwiftUI

/// The one colour the user picks in Settings: it tints the controls and washes the window.
enum Theme {
    static let key = "themeColor"
    static let defaultHex = "#8E8E93"  // gray

    static func color(_ hex: String) -> Color {
        Color(hex: hex) ?? Color(hex: defaultHex) ?? .gray
    }
}

/// Apply the picked colour to a window's controls.
struct Themed: ViewModifier {
    @AppStorage(Theme.key) private var hex = Theme.defaultHex

    func body(content: Content) -> some View {
        content.tint(Theme.color(hex))
    }
}

extension Color {
    /// `#RRGGBB`, the form the setting is stored in.
    init?(hex: String) {
        let digits = hex.hasPrefix("#") ? String(hex.dropFirst()) : hex
        guard digits.count == 6, let value = UInt32(digits, radix: 16) else { return nil }
        self.init(
            .sRGB,
            red: Double((value >> 16) & 0xFF) / 255,
            green: Double((value >> 8) & 0xFF) / 255,
            blue: Double(value & 0xFF) / 255
        )
    }

    var hex: String? {
        guard let rgb = NSColor(self).usingColorSpace(.sRGB) else { return nil }
        let parts = [rgb.redComponent, rgb.greenComponent, rgb.blueComponent]
            .map { Int(($0 * 255).rounded().clamped(to: 0...255)) }
        return String(format: "#%02X%02X%02X", parts[0], parts[1], parts[2])
    }
}

private extension CGFloat {
    func clamped(to range: ClosedRange<CGFloat>) -> CGFloat {
        Swift.min(Swift.max(self, range.lowerBound), range.upperBound)
    }
}
