import SwiftUI

/// Jcode Cloud's compact, dark terminal palette.
enum Theme {
    static let background = Color(hex: 0x090909)
    static let surface = Color(hex: 0x141414)
    static let surfaceElevated = Color(hex: 0x1C1C1C)
    static let border = Color(hex: 0x262626)
    static let borderSoft = Color(hex: 0x1A1A1A)
    static let borderStrong = Color.white.opacity(0.14)
    static let mint = Color(hex: 0x0099FF)
    static let accent = Color(hex: 0x0099FF)
    static let cyan = Color(hex: 0x33ADFF)
    static let accentHover = Color(hex: 0x33ADFF)
    static let graphBlue = Color(hex: 0x6A4CF5)
    static let graphSky = Color(hex: 0xD44DF0)
    static let graphTeal = Color(hex: 0xFF7A3D)
    static let graphViolet = Color(hex: 0x6A4CF5)
    static let graphMagenta = Color(hex: 0xD44DF0)
    static let graphOrange = Color(hex: 0xFF7A3D)
    static let graphCoral = Color(hex: 0xFF5577)
    static let accentTint = Color(hex: 0x0099FF).opacity(0.15)
    static let mintTint = Color(hex: 0x0099FF).opacity(0.15)
    static let textPrimary = Color(hex: 0xFFFFFF)
    static let textSecondary = Color(hex: 0x999999)
    static let textTertiary = Color(hex: 0x666666)
    static let warning = Color(hex: 0xF7C873)
    static let error = Color(hex: 0xFF5577)
    static let success = Color(hex: 0x22C55E)

    static let mintGradient = LinearGradient(
        colors: [Color(hex: 0x33ADFF), Color(hex: 0x0099FF)],
        startPoint: .top,
        endPoint: .bottom
    )
    static let userBubble = LinearGradient(
        colors: [surfaceElevated, surfaceElevated],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )
    static let chrome = LinearGradient(
        colors: [Color.white.opacity(0.05), Color.white.opacity(0)],
        startPoint: .top,
        endPoint: .bottom
    )

    enum Radius {
        static let small: CGFloat = 6
        static let medium: CGFloat = 10
        static let large: CGFloat = 15
        static let bubble: CGFloat = 14
        static let pill: CGFloat = 999
    }

    static func sans(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight, design: .default)
    }

    static func mono(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight, design: .monospaced)
    }

    static func icon(_ size: CGFloat, weight: Font.Weight = .regular) -> Font {
        .system(size: size, weight: weight)
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255
        )
    }
}

struct CompactEdgePads: Equatable {
    var top: CGFloat = 0
    var bottom: CGFloat = 0

    init(safeArea: EdgeInsets) {
        top = safeArea.top < 24 ? 12 : 0
        bottom = safeArea.bottom > 0 ? 0 : 12
    }

    init() {}
}

private struct CompactEdgePadsKey: EnvironmentKey {
    static let defaultValue = CompactEdgePads()
}

extension EnvironmentValues {
    var compactEdgePads: CompactEdgePads {
        get { self[CompactEdgePadsKey.self] }
        set { self[CompactEdgePadsKey.self] = newValue }
    }
}

struct Card<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        content
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
                    .stroke(Theme.border, lineWidth: 1)
            }
    }
}

struct Hairline: View {
    var body: some View {
        Rectangle()
            .fill(Theme.border)
            .frame(height: 1)
            .accessibilityHidden(true)
    }
}

struct BannerStrip<Trailing: View>: View {
    let icon: String
    let tint: Color
    let message: String
    var lineLimit = 3
    @ViewBuilder var trailing: Trailing

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(tint)
                .frame(width: 18)
                .accessibilityHidden(true)
            Text(message)
                .font(.footnote)
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(lineLimit)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            trailing
        }
        .padding(.leading, 12)
        .padding(.trailing, 4)
        .padding(.vertical, 2)
        .frame(minHeight: 48)
        .background(tint.opacity(0.12))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(tint.opacity(0.32), lineWidth: 1)
        }
        .accessibilityElement(children: .combine)
    }
}

struct DismissButton: View {
    let label: String
    let hint: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: "xmark")
                .font(.caption.weight(.bold))
                .foregroundStyle(Theme.textSecondary)
                .frame(width: 44, height: 44)
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
        .accessibilityHint(hint)
    }
}

struct PressableButtonStyle: ButtonStyle {
    var scale: CGFloat = 0.96

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? scale : 1)
            .opacity(configuration.isPressed ? 0.88 : 1)
            .animation(.easeOut(duration: 0.15), value: configuration.isPressed)
    }
}
