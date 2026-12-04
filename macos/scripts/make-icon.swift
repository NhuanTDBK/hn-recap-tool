// Draws the app icon: a digest card (takeaway and points) with an upvote mark.
//
//   swift scripts/make-icon.swift graphite|orange|silver out.png     one 1024 px picture
//   sh scripts/make-icon.sh                                         Resources/AppIcon.icns
import AppKit

struct Style {
    let top, bottom, card, ink, mark: NSColor
}

func rgb(_ hex: Int, _ alpha: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(hex >> 16 & 0xFF) / 255, green: CGFloat(hex >> 8 & 0xFF) / 255,
            blue: CGFloat(hex & 0xFF) / 255, alpha: alpha)
}

let styles = [
    "graphite": Style(top: rgb(0x6B6F7A), bottom: rgb(0x24262C), card: rgb(0xFFFFFF), ink: rgb(0x3A3D45), mark: rgb(0xFF6A1F)),
    "orange": Style(top: rgb(0xFF9A4D), bottom: rgb(0xE84E10), card: rgb(0xFFFFFF), ink: rgb(0x43302A), mark: rgb(0xF05A14)),
    "silver": Style(top: rgb(0xF4F4F6), bottom: rgb(0xB9BAC2), card: rgb(0xFFFFFF), ink: rgb(0x55575F), mark: rgb(0x6E6F77)),
]

let arguments = CommandLine.arguments
guard arguments.count == 3, let style = styles[arguments[1]] else {
    FileHandle.standardError.write(Data("usage: make-icon.swift graphite|orange|silver out.png\n".utf8))
    exit(2)
}

let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1024, pixelsHigh: 1024, bitsPerSample: 8,
                              samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                              bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)

func rounded(_ rect: NSRect, _ radius: CGFloat) -> NSBezierPath {
    NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)
}

func withShadow(blur: CGFloat, drop: CGFloat, alpha: CGFloat, _ draw: () -> Void) {
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowBlurRadius = blur
    shadow.shadowOffset = NSSize(width: 0, height: -drop)
    shadow.shadowColor = NSColor.black.withAlphaComponent(alpha)
    shadow.set()
    draw()
    NSGraphicsContext.restoreGraphicsState()
}

// The Mac icon grid: an 824 px tile centred on a 1024 px canvas.
let tile = rounded(NSRect(x: 100, y: 100, width: 824, height: 824), 186)
withShadow(blur: 28, drop: 12, alpha: 0.35) {
    style.bottom.setFill()
    tile.fill()
}
NSGradient(starting: style.bottom, ending: style.top)!.draw(in: tile, angle: 90)

// A glassy second card peeking out behind the first.
NSColor.white.withAlphaComponent(0.38).setFill()
rounded(NSRect(x: 288, y: 690, width: 448, height: 90), 44).fill()

withShadow(blur: 50, drop: 22, alpha: 0.28) {
    style.card.setFill()
    rounded(NSRect(x: 232, y: 244, width: 560, height: 492), 72).fill()
}

// Upvote mark and the takeaway.
let triangle = NSBezierPath()
triangle.move(to: NSPoint(x: 354, y: 658))
triangle.line(to: NSPoint(x: 420, y: 550))
triangle.line(to: NSPoint(x: 288, y: 550))
triangle.close()
triangle.lineJoinStyle = .round
triangle.lineWidth = 22
style.mark.set()
triangle.fill()
triangle.stroke()

style.ink.setFill()
rounded(NSRect(x: 462, y: 612, width: 270, height: 46), 23).fill()
rounded(NSRect(x: 462, y: 540, width: 190, height: 46), 23).fill()

// Three points.
for (y, width) in [(448, 340), (376, 296), (304, 318)] {
    style.mark.setFill()
    NSBezierPath(ovalIn: NSRect(x: 296, y: y, width: 36, height: 36)).fill()
    style.ink.withAlphaComponent(0.32).setFill()
    rounded(NSRect(x: 372, y: y + 2, width: width, height: 32), 16).fill()
}

NSGraphicsContext.current?.flushGraphics()
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: arguments[2]))
