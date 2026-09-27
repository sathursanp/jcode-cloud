import JCodeKit
import SwiftUI

struct GraphCanvasView: View {
    let nodes: [CloudGraphNode]
    let links: [CloudGraphLink]
    @Binding var selectedNode: CloudGraphNode?
    @State private var zoom = 1.0
    @State private var baseZoom = 1.0
    @State private var offset = CGSize.zero
    @State private var baseOffset = CGSize.zero

    private var visibleNodes: [CloudGraphNode] { Array(nodes.prefix(700)) }

    var body: some View {
        GeometryReader { proxy in
            let points = positions(size: proxy.size)
            Canvas { context, size in
                let centered = positions(size: size)
                let lookup = Dictionary(uniqueKeysWithValues: centered.map { ($0.key, transform($0.value, size: size)) })
                for link in links {
                    guard let start = lookup[String(describing: link.source)],
                        let end = lookup[String(describing: link.target)]
                    else { continue }
                    var edge = Path()
                    edge.move(to: start)
                    edge.addLine(to: end)
                    context.stroke(edge, with: .color(Theme.borderStrong), lineWidth: 0.7)
                }
                for node in visibleNodes {
                    let id = String(describing: node.id)
                    guard let point = lookup[id] else { continue }
                    let size = min(8, max(3, 3 + Double(node.degree).squareRoot() * 0.5))
                    let rect = CGRect(x: point.x - size / 2, y: point.y - size / 2, width: size, height: size)
                    context.fill(Path(ellipseIn: rect), with: .color(color(for: node)))
                }
            }
            .background(Theme.background)
            .contentShape(Rectangle())
            .gesture(SpatialTapGesture().onEnded { value in
                selectedNode = nearestNode(at: value.location, points: points, size: proxy.size)
            })
            .simultaneousGesture(DragGesture().onChanged { value in
                offset = CGSize(width: baseOffset.width + value.translation.width, height: baseOffset.height + value.translation.height)
            }.onEnded { _ in baseOffset = offset })
            .simultaneousGesture(MagnificationGesture().onChanged { value in
                zoom = min(max(baseZoom * value, 0.45), 3)
            }.onEnded { _ in baseZoom = zoom })
            .overlay(alignment: .topLeading) {
                Text("DRAG TO PAN · PINCH TO ZOOM")
                    .font(Theme.mono(8, weight: .medium))
                    .tracking(0.6)
                    .foregroundStyle(Theme.textTertiary)
                    .padding(10)
                    .allowsHitTesting(false)
            }
            .overlay {
                if visibleNodes.isEmpty {
                    ContentUnavailableView("No matching nodes", systemImage: "point.3.connected.trianglepath.dotted", description: Text("Try another search or community."))
                }
            }
        }
        .frame(minHeight: 360)
        .accessibilityLabel("Interactive graph canvas. Drag to pan and pinch to zoom.")
    }

    private func positions(size: CGSize) -> [String: CGPoint] {
        let center = CGPoint(x: size.width / 2, y: size.height / 2)
        let radius = min(size.width, size.height) * 0.44
        return Dictionary(uniqueKeysWithValues: visibleNodes.enumerated().map { index, node in
            let ratio = sqrt(Double(index + 1) / Double(max(visibleNodes.count, 1)))
            let angle = Double(index) * 2.399963
            let point = CGPoint(
                x: center.x + cos(angle) * radius * ratio,
                y: center.y + sin(angle) * radius * ratio
            )
            return (String(describing: node.id), point)
        })
    }

    private func transform(_ point: CGPoint, size: CGSize) -> CGPoint {
        CGPoint(
            x: size.width / 2 + (point.x - size.width / 2) * zoom + offset.width,
            y: size.height / 2 + (point.y - size.height / 2) * zoom + offset.height
        )
    }

    private func nearestNode(at location: CGPoint, points: [String: CGPoint], size: CGSize) -> CloudGraphNode? {
        visibleNodes.min { left, right in
            distance(transform(points[String(describing: left.id)] ?? .zero, size: size), location)
                < distance(transform(points[String(describing: right.id)] ?? .zero, size: size), location)
        }.flatMap { node in
            let point = transform(points[String(describing: node.id)] ?? .zero, size: size)
            return distance(point, location) < 24 ? node : nil
        }
    }

    private func distance(_ left: CGPoint, _ right: CGPoint) -> CGFloat {
        hypot(left.x - right.x, left.y - right.y)
    }

    private func color(for node: CloudGraphNode) -> Color {
        let community = node.community
        let colors = [Theme.accent, Theme.graphBlue, Theme.graphSky, Theme.graphTeal, Theme.graphViolet]
        let index = Int(community.utf8.first ?? 0) % colors.count
        return colors[index]
    }
}
