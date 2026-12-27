import AppKit
import SwiftUI
import simd

/// Keep world coordinates separate from the camera. As in map3d, Fibonacci
/// directions distribute components and their members over independent shells.
struct TDGraphSpace {
    private(set) var positions: [String: SIMD3<Double>] = [:]
    private(set) var radius: Double = 1

    init() {}

    init(_ page: TDGraphPage) {
        let clusters = page.components()
        let spread = max(3, 1.8 * cbrt(Double(page.nodes.count)), sqrt(Double(clusters.count)) * 0.8)
        func direction(_ i: Int, _ n: Int) -> SIMD3<Double> {
            let y = 1 - (2 * Double(i) + 1) / Double(n)
            let r = sqrt(max(0, 1 - y * y))
            let angle = Double(i) * .pi * (3 - sqrt(5))
            return SIMD3(cos(angle) * r, y, sin(angle) * r)
        }
        for (index, group) in clusters.enumerated() {
            let dominant = index == 0 && group.count > page.nodes.count / 2
            let center = dominant ? .zero : direction(index, clusters.count) * spread
            // The component root is its hub. Fill successive shells around it
            // in breadth-first order, keeping graph distance visible in depth.
            positions[group[0]] = center
            var start = 1, ring = 1
            while start < group.count {
                let count = min(group.count - start, 10 * ring * ring)
                for i in 0..<count {
                    positions[group[start + i]] = center + direction(i, count) * Double(ring)
                }
                start += count
                ring += 1
            }
        }
        guard let first = positions.values.first else { return }
        var lo = first, hi = first
        for p in positions.values { lo = simd_min(lo, p); hi = simd_max(hi, p) }
        let center = (lo + hi) / 2
        positions = positions.mapValues { $0 - center }
        radius = max(1, (positions.values.map { simd_length($0) }.max() ?? 0) + 0.32)
    }
}

struct TDGraphOrbit {
    var yaw = 0.54, pitch = -0.35
    var scale: CGFloat = 1
    var target: String?
    var pan = CGSize.zero

    mutating func drag(_ delta: CGSize, panning: Bool) {
        if panning {
            pan.width += delta.width
            pan.height += delta.height
        } else {
            yaw = (yaw + delta.width * 0.008).truncatingRemainder(dividingBy: 2 * .pi)
            pitch = min(1.55, max(-1.55, pitch - delta.height * 0.008))
        }
    }

    mutating func zoom(_ factor: CGFloat, around anchor: CGSize = .zero) {
        let next = min(48, max(0.25, scale * factor))
        pan.width = anchor.width + (pan.width - anchor.width) * next / scale
        pan.height = anchor.height + (pan.height - anchor.height) * next / scale
        scale = next
    }

    mutating func focus(_ id: String, in space: TDGraphSpace) {
        target = id
        pan = .zero
        scale = max(scale, min(48, space.radius / 2.2))
    }

    mutating func fit() {
        target = nil
        pan = .zero
        scale = 1
    }

    struct Point {
        let id: String
        let center: CGPoint
        let radius, depth: CGFloat
    }

    func project(_ space: TDGraphSpace, size: CGSize) -> [Point] {
        let origin = target.flatMap { space.positions[$0] } ?? .zero
        let cy = cos(yaw), sy = sin(yaw), cp = cos(pitch), sp = sin(pitch)
        // The entire world remains in front of the lens, even on an orbit
        // around an outer node. Zoom changes focal length, not clipping planes.
        let distance = 3 * space.radius
        let focal = max(1, min(size.width, size.height) - 30) * 1.31 * scale
        return space.positions.map { id, position in
            let p = position - origin
            let x = cy * p.x + sy * p.z
            let z = cy * p.z - sy * p.x
            let y = cp * p.y - sp * z
            let depth = distance - sp * p.y - cp * z
            let ratio = focal / depth
            let center = CGPoint(x: size.width / 2 + pan.width + x * ratio,
                                 y: size.height / 2 + pan.height - y * ratio)
            return Point(id: id, center: center, radius: min(32, max(2, ratio * 0.135)), depth: depth)
        }.sorted { ($0.depth, $0.id) > ($1.depth, $1.id) }
    }

    static func hit(_ location: CGPoint, in points: [Point], label: String? = nil) -> String? {
        var closest: String?, gap: CGFloat = 6
        for p in points.reversed() {
            let d = hypot(location.x - p.center.x, location.y - p.center.y) - p.radius
            if d <= 0 { return p.id }
            if d < gap { gap = d; closest = p.id }
        }
        return label ?? closest
    }
}

/// Reserve projected node footprints before placing captions. Index on both
/// axes to avoid comparing every candidate caption to all 1,000 nodes.
struct TDGraphFootprints {
    private var cells: [SIMD2<Int>: [CGRect]] = [:]

    init(_ points: [TDGraphOrbit.Point]) {
        for p in points {
            let r = p.radius + 2
            let rect = CGRect(x: p.center.x - r, y: p.center.y - r, width: r * 2, height: r * 2)
            for x in Self.indices(rect.minX, rect.maxX) {
                for y in Self.indices(rect.minY, rect.maxY) {
                    cells[SIMD2(x, y), default: []].append(rect)
                }
            }
        }
    }

    private static func indices(_ lo: CGFloat, _ hi: CGFloat) -> ClosedRange<Int> {
        Int(floor(lo / 32))...Int(floor(hi / 32))
    }

    func clear(_ box: CGRect) -> Bool {
        for x in Self.indices(box.minX, box.maxX) {
            for y in Self.indices(box.minY, box.maxY) {
                if cells[SIMD2(x, y)]?.contains(where: { $0.intersects(box) }) == true { return false }
            }
        }
        return true
    }
}

struct TDGraph3D: View {
    let page: TDGraphPage
    let space: TDGraphSpace
    @Binding var orbit: TDGraphOrbit
    let mode: String
    let selection: String?
    let select: (String?, Bool) -> Void

    var body: some View {
        GeometryReader { geo in
            let size = geo.size
            let points = orbit.project(space, size: size)
            let labels = labels(points, in: size)
            Canvas { context, bounds in
                draw(points, labels: labels, in: &context, size: bounds)
            }
            .overlay(GraphInput(page: page, hit: { location in
                let label = labels.first { $0.box.contains(location) }?.id
                return TDGraphOrbit.hit(location, in: points, label: label)
            }, zoom: { factor, cursor in
                orbit.zoom(factor, around: CGSize(width: cursor.x - size.width / 2, height: cursor.y - size.height / 2))
            }, drag: { _, delta in
                orbit.drag(delta, panning: NSEvent.modifierFlags.contains(.option))
            }, click: select, focus: { orbit.fit() }))
            .overlay(alignment: .bottomLeading) {
                Text("Ziehen zum Drehen · ⌥ Ziehen zum Verschieben · Scrollen zum Zoomen")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    .padding(6).background(.regularMaterial, in: Capsule()).padding(6)
                    .allowsHitTesting(false)
            }
        }
    }

    private struct Caption {
        let id, title: String
        let box: CGRect
    }

    private func labels(_ points: [TDGraphOrbit.Point], in size: CGSize) -> [Caption] {
        let neighbors = selection.flatMap { page.neighbors[$0] } ?? []
        let maximum = max(4, min(35, Int(size.width * size.height / 18000)))
        let footprints = TDGraphFootprints(points)
        var result: [Caption] = []
        let font = NSFont.systemFont(ofSize: 11, weight: .medium)
        let viewport = CGRect(origin: .zero, size: size)
        // Prefer selection and immediate neighbors, then hubs, then foreground.
        for priority in [2, 1, 0] {
            for p in points.reversed() where viewport.contains(p.center) {
                guard let node = page.byID[p.id] else { continue }
                if selection != nil && selection != p.id && !neighbors.contains(p.id) { continue }
                let rank = selection == p.id ? 2 : (["area","project","task","decision","tool"].contains(node.kind) ? 1 : 0)
                guard rank == priority else { continue }
                let title = node.caption + String(node.title.prefix(26)) + (node.title.dropFirst(26).isEmpty ? "" : "…")
                let width = min(size.width - 8, ceil((title as NSString).size(withAttributes: [.font: font]).width) + 12)
                let left = max(4, min(size.width - width - 4, p.center.x - width / 2))
                for top in [p.center.y + p.radius + 6, p.center.y - p.radius - 25] {
                    let box = CGRect(x: left, y: top, width: width, height: 19)
                    guard top > 1, box.maxY < size.height - 34, footprints.clear(box),
                          !result.contains(where: { $0.box.insetBy(dx: -3, dy: -2).intersects(box) }) else { continue }
                    result.append(Caption(id: p.id, title: title, box: box))
                    if result.count >= maximum { return result }
                    break
                }
            }
        }
        return result
    }

    private func draw(_ points: [TDGraphOrbit.Point], labels: [Caption], in context: inout GraphicsContext, size: CGSize) {
        let screen = Dictionary(uniqueKeysWithValues: points.map { ($0.id, $0) })
        let neighbors = selection.flatMap { page.neighbors[$0] } ?? []
        var normal = Path(), active = Path()
        for edge in page.links {
            guard let a = screen[edge.source], let b = screen[edge.target] else { continue }
            if edge.source == selection || edge.target == selection {
                active.move(to: a.center)
                active.addLine(to: b.center)
            } else {
                normal.move(to: a.center)
                normal.addLine(to: b.center)
            }
        }
        context.stroke(normal, with: .color(.secondary.opacity(selection == nil ? 0.44 : 0.15)), lineWidth: 0.85)
        context.stroke(active, with: .color(.pink.opacity(0.82)), lineWidth: 1.7)
        let viewport = CGRect(origin: .zero, size: size).insetBy(dx: -40, dy: -40)
        for p in points where viewport.contains(p.center) {
            guard let node = page.byID[p.id] else { continue }
            let r = p.radius, tone = node.color(mode: mode)
            let rect = CGRect(x: p.center.x - r, y: p.center.y - r, width: 2 * r, height: 2 * r)
            let ball = Path(ellipseIn: rect)
            let light = CGPoint(x: p.center.x - 0.34 * r, y: p.center.y - 0.4 * r)
            let colors = Gradient(colors: [.white, tone, tone, .black])
            context.fill(ball, with: .radialGradient(colors, center: light, startRadius: 0, endRadius: 1.6 * r))
            if selection != nil && selection != p.id && !neighbors.contains(p.id) {
                context.fill(ball, with: .color(Color(nsColor: .windowBackgroundColor).opacity(0.65)))
            } else {
                context.stroke(ball, with: .color(tone.opacity(0.8)), lineWidth: 0.8)
            }
        }
        if let selection, let p = screen[selection] {
            let r = p.radius + 4
            let ring = CGRect(x: p.center.x - r, y: p.center.y - r, width: 2 * r, height: 2 * r)
            context.stroke(Path(ellipseIn: ring), with: .color(.pink), lineWidth: 2)
        }
        for label in labels {
            let box = Path(roundedRect: label.box, cornerRadius: 5)
            context.fill(box, with: .color(Color(nsColor: .windowBackgroundColor).opacity(0.91)))
            if selection == label.id { context.stroke(box, with: .color(.pink.opacity(0.5))) }
            context.draw(Text(label.title).font(.system(size: 11, weight: .medium)),
                         at: CGPoint(x: label.box.midX, y: label.box.midY))
        }
    }
}
