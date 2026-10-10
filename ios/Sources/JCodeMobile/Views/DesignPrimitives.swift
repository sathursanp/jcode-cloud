import SwiftUI

/// Web-style gradient surface for one hero moment per screen.
/// Fixed hues from Theme, no fixed height, so Dynamic Type grows the tile.
struct GradientTile<Content: View>: View {
    enum Tone {
        case magenta, violet, orange

        var hues: [Color] {
            return switch self {
            case .magenta: [Theme.graphMagenta, Theme.graphCoral]
            case .violet: [Theme.graphViolet, Theme.graphMagenta]
            case .orange: [Theme.graphOrange, Theme.graphCoral]
            }
        }
    }

    var tone: Tone = .magenta
    @ViewBuilder var content: Content

    var body: some View {
        content
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                ZStack {
                    LinearGradient(colors: tone.hues, startPoint: .topLeading, endPoint: .bottomTrailing)
                    // ponytail: one radial highlight stands in for the web's two-ellipse composition. Add a second ellipse if design review asks.
                    RadialGradient(
                        colors: [Theme.textPrimary.opacity(0.14), .clear],
                        center: .topTrailing,
                        startRadius: 0,
                        endRadius: 260
                    )
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
    }
}
