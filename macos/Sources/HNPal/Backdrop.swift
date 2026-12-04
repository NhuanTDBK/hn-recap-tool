import SwiftUI

/// A soft wash of the theme colour behind the whole window. Glass only reads as glass when there is
/// something behind it.
struct Backdrop: View {
    @AppStorage(Theme.key) private var hex = Theme.defaultHex
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    var body: some View {
        ZStack {
            Color(nsColor: .windowBackgroundColor)
            if !reduceTransparency {
                Theme.color(hex)
                    // Stronger at the sidebar side, faint behind the text.
                    .mask(LinearGradient(stops: [
                        .init(color: .black, location: 0),
                        .init(color: .black.opacity(0.7), location: 0.2),
                        .init(color: .black.opacity(0.3), location: 0.55),
                        .init(color: .black.opacity(0.25), location: 1),
                    ], startPoint: .leading, endPoint: .trailing))
                    .opacity(0.35)
            }
        }
        .ignoresSafeArea()
    }
}
