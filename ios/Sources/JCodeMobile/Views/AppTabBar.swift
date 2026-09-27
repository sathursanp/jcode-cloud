import SwiftUI

struct AppTabBar: View {
    @Binding var selection: AppTab

    var body: some View {
        HStack(spacing: 4) {
            ForEach(AppTab.allCases) { tab in
                Button {
                    selection = tab
                } label: {
                    VStack(spacing: 4) {
                        Image(systemName: tab.symbol)
                            .font(.subheadline.weight(.semibold))
                        Text(tab.title)
                            .font(.caption2.weight(.medium))
                    }
                    .foregroundStyle(selection == tab ? Theme.accent : Theme.textTertiary)
                    .frame(maxWidth: .infinity)
                    .frame(height: 48)
                    .background {
                        if selection == tab {
                            Capsule(style: .continuous)
                                .fill(Theme.mintTint)
                                .overlay {
                                    Capsule(style: .continuous)
                                        .stroke(Theme.accent.opacity(0.4), lineWidth: 1)
                                }
                        }
                    }
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("tab_\(tab.title)")
                .accessibilityLabel(tab.title)
                .accessibilityAddTraits(selection == tab ? .isSelected : [])
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 8)
        .background {
            Capsule(style: .continuous)
                .fill(.ultraThinMaterial)
                .overlay {
                    Capsule(style: .continuous).fill(Theme.surfaceElevated.opacity(0.82))
                }
        }
        .overlay {
            Capsule(style: .continuous).stroke(Theme.borderStrong, lineWidth: 1)
        }
        .shadow(color: Theme.background.opacity(0.65), radius: 16, y: 8)
        .padding(.horizontal, 20)
        .padding(.top, 4)
        .padding(.bottom, 8)
        .animation(.snappy(duration: 0.2), value: selection)
    }
}
