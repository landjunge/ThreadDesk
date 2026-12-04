import AppKit

NSApplication.shared.setActivationPolicy(.prohibited)
let initial = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1200, height: 900)
let window = NSWindow(contentRect: NSRect(x: 40, y: 50, width: 940, height: 650),
                      styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
let reference = Unmanaged.passUnretained(window).toOpaque()
let store = FamilyMagnetStore.standard()
attachMagnet(reference)
attachMagnet(reference)
guard let toolbar = window.toolbar,
      toolbar.centeredItemIdentifier?.rawValue == "ThreadDeskFamilyMagnet",
      let button = toolbar.items.first(where: { $0.itemIdentifier == toolbar.centeredItemIdentifier })?.view as? NSButton,
      button.isEnabled, button.state == .on, button.image?.isTemplate == true,
      button.contentTintColor != .secondaryLabelColor,
      window.frame == initial else {
    fatalError("ThreadDesk did not start in the shared geometry with its magnet centered")
}
window.contentView?.superview?.layoutSubtreeIfNeeded()
let buttonCenter = button.convert(NSPoint(x: button.bounds.midX, y: button.bounds.midY), to: nil)
precondition(abs(buttonCenter.x - window.frame.width / 2) <= 0.5,
             "The AppKit toolbar did not lay out the magnet at the exact horizontal midpoint")

func waitUntil(_ condition: () -> Bool) -> Bool {
    let deadline = Date().addingTimeInterval(3)
    while !condition() && Date() < deadline {
        RunLoop.main.run(until: Date().addingTimeInterval(0.01))
    }
    return condition()
}

let moved = initial.insetBy(dx: 30, dy: 32)
_ = try store.publish(moved)
precondition(waitUntil { window.frame == moved }, "A peer's frame was not applied")
button.performClick(nil)
let disabled = try store.read()
precondition(disabled.enabled == false && button.contentTintColor == .secondaryLabelColor)
let independent = moved.offsetBy(dx: 20, dy: 23)
window.setFrame(independent, display: false)
let toggleFrame = window.frame
_ = try store.publish(initial)
precondition(window.frame == toggleFrame && button.state == .off)
button.performClick(nil)
let enabled = try store.read()
precondition(enabled.enabled && enabled.frame?.rect == toggleFrame && button.state == .on,
             "Re-enabling did not publish the current window")
print("ThreadDesk AppKit toolbar and shared native frames verified")
