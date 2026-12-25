// Draws Maneki's app icon: a white cat face on orange, 1024 px, opaque.
import AppKit
let size = 1024.0
import ImageIO
let cg = CGContext(data: nil, width: 1024, height: 1024, bitsPerComponent: 8, bytesPerRow: 0,
    space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
NSGraphicsContext.current = NSGraphicsContext(cgContext: cg, flipped: false)
let orange = NSColor(srgbRed: 0.91, green: 0.416, blue: 0.18, alpha: 1)
let dark = NSColor(srgbRed: 0.25, green: 0.12, blue: 0.06, alpha: 1)
orange.setFill(); NSRect(x: 0, y: 0, width: size, height: size).fill()
NSColor.white.setFill()
// Ears
for (x0, x1, x2) in [(250.0, 330.0, 455.0), (774.0, 694.0, 569.0)] {
    let ear = NSBezierPath()
    ear.move(to: NSPoint(x: x0, y: 560)); ear.line(to: NSPoint(x: x1, y: 830)); ear.line(to: NSPoint(x: x2, y: 650)); ear.close(); ear.fill()
}
// Head
NSBezierPath(ovalIn: NSRect(x: 222, y: 190, width: 580, height: 520)).fill()
dark.setFill()
// Eyes: closed, happy arcs
for cx in [400.0, 624.0] {
    let eye = NSBezierPath()
    eye.appendArc(withCenter: NSPoint(x: cx, y: 470), radius: 46, startAngle: 20, endAngle: 160)
    eye.lineWidth = 22; eye.lineCapStyle = .round; dark.setStroke(); eye.stroke()
}
// Nose and mouth
let nose = NSBezierPath(); nose.move(to: NSPoint(x: 482, y: 400)); nose.line(to: NSPoint(x: 542, y: 400)); nose.line(to: NSPoint(x: 512, y: 365)); nose.close(); nose.fill()
for (s, e, cx) in [(200.0, 340.0, 482.0), (200.0, 340.0, 542.0)] {
    let m = NSBezierPath(); m.appendArc(withCenter: NSPoint(x: cx, y: 345), radius: 30, startAngle: s, endAngle: e)
    m.lineWidth = 16; m.lineCapStyle = .round; m.stroke()
}
NSGraphicsContext.current = nil
let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, "public.png" as CFString, 1, nil)!
CGImageDestinationAddImage(dest, cg.makeImage()!, nil)
precondition(CGImageDestinationFinalize(dest))
