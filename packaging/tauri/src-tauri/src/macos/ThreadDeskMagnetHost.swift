import AppKit
import ObjectiveC

private final class ThreadDeskMagnetToolbar: NSObject, NSToolbarDelegate {
    private static let identifier = NSToolbarItem.Identifier("ThreadDeskFamilyMagnet")
    private static let green = NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            ? NSColor(srgbRed: 123.0 / 255, green: 218.0 / 255, blue: 167.0 / 255, alpha: 1)
            : NSColor(srgbRed: 36.0 / 255, green: 105.0 / 255, blue: 67.0 / 255, alpha: 1)
    }
    private let magnet: FamilyWindowMagnet
    private let button = NSButton()
    private let german = Locale.preferredLanguages.first?.hasPrefix("de") == true

    init(window: NSWindow) {
        let start = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame ?? window.frame
        magnet = FamilyWindowMagnet(window: window, initialFrame: start,
                                    hasPeers: FamilyWindowMagnet.hasRunningPeers())
        super.init()
        button.image = FamilyWindowMagnet.icon
        button.imagePosition = .imageOnly
        button.bezelStyle = .toolbar
        button.setButtonType(.pushOnPushOff)
        button.target = self
        button.action = #selector(toggle)
        button.setAccessibilityLabel(german ? "Magnetmodus" : "Magnet mode")
        magnet.onStateChange = { [weak self] _ in self?.updateButton() }

        let toolbar = NSToolbar(identifier: "ThreadDeskWindowToolbar")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        toolbar.centeredItemIdentifier = Self.identifier
        window.toolbar = toolbar
        window.toolbarStyle = .unifiedCompact
        updateButton()
    }

    private func updateButton() {
        let enabled = magnet.state?.enabled == true
        button.isEnabled = magnet.state != nil
        button.state = enabled ? .on : .off
        button.contentTintColor = enabled ? Self.green : .secondaryLabelColor
        if !button.isEnabled {
            button.toolTip = german ? "Magnetmodus nicht verfügbar" : "Magnet mode unavailable"
        } else if enabled {
            button.toolTip = german ? "Magnetmodus ausschalten" : "Turn magnet mode off"
        } else {
            button.toolTip = german ? "Magnetmodus einschalten" : "Turn magnet mode on"
        }
        button.setAccessibilityHelp(button.toolTip)
        button.setAccessibilityValue(german ? (enabled ? "Aktiv" : "Aus") : (enabled ? "On" : "Off"))
    }

    @objc private func toggle() { magnet.toggle() }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, Self.identifier, .flexibleSpace]
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar: Bool) -> NSToolbarItem? {
        guard identifier == Self.identifier else { return nil }
        let item = NSToolbarItem(itemIdentifier: identifier)
        item.label = german ? "Magnetmodus" : "Magnet mode"
        item.view = button
        return item
    }
}

private var toolbarAttachment: UInt8 = 0

@_cdecl("td_family_magnet_attach")
func attachMagnet(_ windowReference: UnsafeMutableRawPointer) {
    precondition(Thread.isMainThread)
    let window = Unmanaged<NSWindow>.fromOpaque(windowReference).takeUnretainedValue()
    guard objc_getAssociatedObject(window, &toolbarAttachment) == nil else { return }
    let toolbar = ThreadDeskMagnetToolbar(window: window)
    objc_setAssociatedObject(window, &toolbarAttachment, toolbar, .OBJC_ASSOCIATION_RETAIN_NONATOMIC)
}

typealias FocusCompletion = @convention(c) (UnsafeMutableRawPointer, Int32) -> Void

private enum FocusResult: Int32 {
    case focused, missing, failed, uncertain
}

@_cdecl("td_family_magnet_focus")
func focusFamilyWindow(_ windowReference: UnsafeMutableRawPointer, _ target: UnsafePointer<CChar>,
                      _ context: UnsafeMutableRawPointer, _ callback: FocusCompletion) {
    precondition(Thread.isMainThread)
    let window = Unmanaged<NSWindow>.fromOpaque(windowReference).takeUnretainedValue()
    guard NSApp.isActive, NSApp.keyWindow === window, window.isVisible,
          let product = String(validatingUTF8: target),
          let identifier = FamilyWindowMagnet.bundleIDs[product] else {
        callback(context, FocusResult.failed.rawValue)
        return
    }
    let registered = NSWorkspace.shared.urlForApplication(withBundleIdentifier: identifier)
    let running = NSRunningApplication.runningApplications(withBundleIdentifier: identifier)
        .filter { !$0.isTerminated }
        .compactMap(\.bundleURL)
    guard ([registered].compactMap { $0 } + running).contains(where: {
        Bundle(url: $0)?.bundleIdentifier == identifier
    }) else {
        callback(context, FocusResult.missing.rawValue)
        return
    }
    FamilyWindowMagnet.focus(product) { opened in
        guard opened else {
            callback(context, FocusResult.uncertain.rawValue)
            return
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 2
        func confirmFocus() {
            if NSWorkspace.shared.frontmostApplication?.bundleIdentifier == identifier {
                callback(context, FocusResult.focused.rawValue)
            } else if ProcessInfo.processInfo.systemUptime >= deadline {
                callback(context, FocusResult.uncertain.rawValue)
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.05, execute: confirmFocus)
            }
        }
        confirmFocus()
    }
}
