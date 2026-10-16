import JCodeKit
import SwiftUI

struct RootView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        GeometryReader { proxy in
            ZStack {
                Theme.background.ignoresSafeArea()
                if model.activeServer == nil {
                    LoginView()
                } else {
                    appShell(topInset: proxy.safeAreaInsets.top)
                }
                if model.activeServer != nil, !model.apiReady {
                    LaunchView()
                        .transition(.opacity)
                        .zIndex(1)
                }
            }
            .animation(.easeOut(duration: 0.3), value: model.apiReady)
            .environment(\.compactEdgePads, CompactEdgePads(safeArea: proxy.safeAreaInsets))
            .task {
                await model.bootstrapFromBackend()
            }
            .task {
                await model.waitForAPI()
            }
        }
    }

    /// Tab screens scroll under the status bar. An opaque `background` strip covers the top
    /// safe-area inset so content never shows through the clock. Chat has its own header.
    private func appShell(topInset: CGFloat) -> some View {
        Group {
            switch model.selectedTab {
            case .dashboard: DashboardView()
            case .chat: ChatView()
            case .brain: BrainView()
            case .graphs: GraphsView()
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .top) {
            if model.selectedTab != .chat {
                Theme.background
                    .frame(height: topInset)
                    .ignoresSafeArea(edges: .top)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if model.selectedTab != .chat {
                AppTabBar(selection: Binding(
                    get: { model.selectedTab },
                    set: { model.selectedTab = $0 }
                ))
            }
        }
    }
}
