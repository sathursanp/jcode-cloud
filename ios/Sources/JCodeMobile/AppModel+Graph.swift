import JCodeKit

@MainActor
extension AppModel {
    static let graphNames = ["jcode-cloud", "jcode", "telemetry", "clipton", "clearbooks"]

    func refreshGraph(name: String? = nil) async {
        guard let client = cloudClient else { return }
        if let name { selectedGraphName = name }
        do {
            cloudState.currentGraph = try await client.fetchGraph(name: selectedGraphName)
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }
}
