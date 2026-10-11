import SwiftUI

/// Opaque bottom tab bar: `background` canvas, top hairline `borderSoft`.
/// Active item = `textPrimary` with a 2pt accent indicator bar above it; inactive = `textSecondary`.
struct AppTabBar: View {
    @Binding var selection: AppTab

    var body: some View {
        HStack(spacing: 0) {
            ForEach(AppTab.allCases) { tab in
                let isSelected = selection == tab
                Button {
                    selection = tab
                } label: {
                    VStack(spacing: 4) {
                        Capsule()
                            .fill(isSelected ? Theme.accent : Color.clear)
                            .frame(width: 28, height: 2)
                        Image(systemName: tab.symbol)
                            .font(Theme.icon(20, weight: .medium))
                            .frame(height: 22)
                        Text(tab.title)
                            .font(Theme.sans(11, weight: .medium))
                    }
                    .foregroundStyle(isSelected ? Theme.textPrimary : Theme.textSecondary)
                    .frame(maxWidth: .infinity)
                    .frame(height: 52)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("tab_\(tab.title)")
                .accessibilityLabel(tab.title)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
            }
        }
        .frame(height: 56)
        .padding(.horizontal, 8)
        .background(Theme.background.ignoresSafeArea(edges: .bottom))
        .overlay(alignment: .top) {
            Rectangle()
                .fill(Theme.borderSoft)
                .frame(height: 1)
        }
        .animation(.easeOut(duration: 0.15), value: selection)
    }
}
