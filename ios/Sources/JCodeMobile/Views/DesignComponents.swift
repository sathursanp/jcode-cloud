import SwiftUI

/// Primary CTA: white capsule, `Theme.background` text, 15pt medium, 40pt visual height,
/// press scale 0.98. Hit area is at least 44pt tall. Dimmed when disabled.
///
/// Usage: `Button("Create a session") { }.buttonStyle(.pill)`
struct PillButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.sans(15, weight: .medium))
            .foregroundStyle(Theme.background)
            .padding(.horizontal, 16)
            .frame(minHeight: 40)
            .background(Capsule().fill(Theme.textPrimary))
            .frame(minHeight: 44)
            .contentShape(Rectangle())
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .opacity(isEnabled ? 1 : 0.4)
            .animation(.easeOut(duration: 0.15), value: configuration.isPressed)
    }
}

/// Secondary action: transparent capsule with a 1px `Theme.border` stroke, `textSecondary`
/// 15pt medium text, 40pt visual height, press scale 0.98. Hit area is at least 44pt tall.
///
/// Usage: `Button("Refresh") { }.buttonStyle(.quiet)`
struct QuietButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.sans(15, weight: .medium))
            .foregroundStyle(Theme.textSecondary)
            .padding(.horizontal, 16)
            .frame(minHeight: 40)
            .overlay {
                Capsule().stroke(Theme.border, lineWidth: 1)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .opacity(isEnabled ? 1 : 0.4)
            .animation(.easeOut(duration: 0.15), value: configuration.isPressed)
    }
}

extension ButtonStyle where Self == PillButtonStyle {
    static var pill: PillButtonStyle { PillButtonStyle() }
}

extension ButtonStyle where Self == QuietButtonStyle {
    static var quiet: QuietButtonStyle { QuietButtonStyle() }
}

/// Tool-call or plan-item pill: `surfaceElevated`, 1px `borderSoft`, `Radius.medium`,
/// 11pt, min height 31, padding 5/9. `isExpanded` switches the text to `textPrimary`.
/// Non-interactive. If a caller makes it tappable, wrap it in a Button with a 44pt hit area.
///
/// Usage: `ActivityPill("read · DESIGN_SYSTEM.md", systemImage: "doc.text")`
struct ActivityPill: View {
    let label: String
    var systemImage: String? = nil
    var isExpanded: Bool = false

    init(_ label: String, systemImage: String? = nil, isExpanded: Bool = false) {
        self.label = label
        self.systemImage = systemImage
        self.isExpanded = isExpanded
    }

    var body: some View {
        HStack(spacing: 6) {
            if let systemImage {
                Image(systemName: systemImage)
                    .accessibilityHidden(true)
            }
            Text(label)
        }
        .font(Theme.sans(11))
        .foregroundStyle(isExpanded ? Theme.textPrimary : Theme.textSecondary)
        .padding(.vertical, Theme.Metric.pillVertical)
        .padding(.horizontal, Theme.Metric.pillHorizontal)
        .frame(minHeight: 31)
        .background(
            Theme.surfaceElevated,
            in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.borderSoft, lineWidth: 1)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Filter or folder chip: capsule, 13pt, 32pt visual height, 44pt hit area.
/// Selected = `accent` text, `accentTint` fill, `accent` border, and the `.isSelected` trait.
/// Unselected = `textSecondary` text and a `border` stroke.
///
/// Usage: `SelectableChip("Rules", systemImage: "folder", isSelected: isOn) { isOn.toggle() }`
struct SelectableChip: View {
    let label: String
    var systemImage: String? = nil
    let isSelected: Bool
    let action: () -> Void

    init(_ label: String, systemImage: String? = nil, isSelected: Bool, action: @escaping () -> Void) {
        self.label = label
        self.systemImage = systemImage
        self.isSelected = isSelected
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                if let systemImage {
                    Image(systemName: systemImage)
                        .accessibilityHidden(true)
                }
                Text(label)
            }
            .font(Theme.sans(13))
            .foregroundStyle(isSelected ? Theme.accent : Theme.textSecondary)
            .padding(.horizontal, 12)
            .frame(minHeight: 32)
            .background(Capsule().fill(isSelected ? Theme.accentTint : Color.clear))
            .overlay {
                Capsule().stroke(isSelected ? Theme.accent : Theme.border, lineWidth: 1)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}
