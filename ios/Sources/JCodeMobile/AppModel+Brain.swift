import Foundation
import JCodeKit

@MainActor
extension AppModel {
    func refreshBrainPages() async {
        guard let client = cloudClient else { return }
        do {
            cloudState.brainPages = try await client.fetchBrainPages()
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func openBrainPage(path: String) async {
        guard let client = cloudClient else { return }
        do {
            cloudState.currentBrainPage = try await client.fetchBrainPage(path: path)
            cloudState.brainBacklinks = try await client.fetchBrainBacklinks(path: path)
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func searchBrain(_ query: String) async {
        guard let client = cloudClient else { return }
        guard !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            cloudState.brainSearchResults = []
            return
        }
        do {
            cloudState.brainSearchResults = try await client.searchBrain(query: query)
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func saveBrainPage(path: String, content: String) async throws {
        guard let client = cloudClient else { return }
        let expectedRevision = cloudState.currentBrainPage?.revision
        cloudState.currentBrainPage = try await client.saveBrainPage(
            path: path,
            content: content,
            expectedRevision: expectedRevision
        )
        await openBrainPage(path: path)
    }
}
