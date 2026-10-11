import JCodeKit
import SwiftUI

/// Usage as a horizontal pager of provider cards: "All providers" first, then one card per provider.
/// Page dots sit under the pager. `selectedProvider` is lifted to the Dashboard (nil = All) so the
/// Token flow panel can follow the card in view.
struct UsagePanel: View {
    let response: CloudUsageResponse?
    let tokens: CloudTokensResponse?
    @Binding var selectedProvider: String?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Scroll id of the first page. Provider pages use the provider name.
    static let allPageID = "__all_providers__"

    private var providers: [CloudUsageProvider] { response?.providers ?? [] }
    private var pageIDs: [String] { [Self.allPageID] + providers.map(\.name) }
    private var activeID: String { selectedProvider ?? Self.allPageID }

    /// Maps the pager's scroll id to the lifted selection. The All page is nil.
    private var pageSelection: Binding<String?> {
        Binding(
            get: { activeID },
            set: { newValue in
                selectedProvider = (newValue == nil || newValue == Self.allPageID) ? nil : newValue
            }
        )
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            DashboardSectionHeading(title: "Usage") {
                Eyebrow("Swipe · \(providers.count) providers")
            }
            if providers.isEmpty {
                PanelCard {
                    EmptyPanel(message: "Usage data is not available yet.")
                }
            } else {
                pager
                pageDots
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var pager: some View {
        ScrollView(.horizontal) {
            LazyHStack(spacing: 10) {
                AllProvidersCard(providers: providers)
                    .id(Self.allPageID)
                ForEach(providers) { provider in
                    UsageProviderCard(provider: provider, tokens: tokens)
                        .id(provider.name)
                }
            }
            .scrollTargetLayout()
        }
        .scrollTargetBehavior(.viewAligned)
        .scrollPosition(id: pageSelection)
        .contentMargins(.horizontal, 16)
        .scrollIndicators(.hidden)
        // Bleed to the screen edges so the next card peeks past the 16pt page margin.
        .padding(.horizontal, -16)
        .accessibilityIdentifier("usage_pager")
    }

    private var pageDots: some View {
        HStack(spacing: 0) {
            ForEach(pageIDs, id: \.self) { id in
                let isActive = id == activeID
                Button {
                    withAnimation(reduceMotion ? nil : .smooth) {
                        pageSelection.wrappedValue = id
                    }
                } label: {
                    Capsule()
                        .fill(isActive ? Theme.textPrimary : Theme.dotIdle)
                        .frame(width: isActive ? 16 : 6, height: 6)
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(id == Self.allPageID ? "All providers" : id)
                .accessibilityHint("Shows this page of usage")
                .accessibilityAddTraits(isActive ? .isSelected : [])
            }
        }
        .frame(maxWidth: .infinity)
        .animation(reduceMotion ? nil : .smooth, value: activeID)
    }
}
