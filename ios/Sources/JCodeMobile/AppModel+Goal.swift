import Foundation
import JCodeKit

/// `/goal`: the Cloud API keeps the session working until an Opus judge says the goal is met.
@MainActor
extension AppModel {
    /// Goals belong to the lead session, never to an inspected worker.
    var goalSessionID: String? { parentSessionID ?? session.sessionID }

    func refreshGoal() async {
        guard let client = cloudClient, let sessionID = goalSessionID else {
            goal = nil
            stopGoalPolling()
            return
        }
        // Not `try?`: it would flatten `CloudGoal??` and turn "no goal" (null) into a failure.
        let next: CloudGoal?
        do { next = try await client.goal(sessionID: sessionID) } catch { return }
        guard goalSessionID == sessionID else { return }
        goal = next
        if next?.isActive == true { startGoalPolling() } else { stopGoalPolling() }
    }

    func runGoalCommand(_ argument: String) async {
        let text = argument.trimmingCharacters(in: .whitespacesAndNewlines)
        switch text.lowercased() {
        case "":
            if let goal {
                let reason = goal.lastReason.isEmpty ? "" : " Judge: \(goal.lastReason)"
                postGoalNotice("Goal (\(goal.status), pass \(goal.turns)/\(goal.maxTurns)): \(goal.objective).\(reason)")
            } else {
                postGoalNotice("No goal set. Use /goal <objective> to start one.")
            }
        case "pause": await pauseGoal()
        case "resume": await resumeGoal()
        case "clear": await clearGoal()
        default: await setGoal(text)
        }
    }

    func setGoal(_ objective: String) async {
        await goalRequest { client, sessionID in
            _ = try await client.setGoal(sessionID: sessionID, objective: objective)
        }
        if let sessionID = goalSessionID { await hydrateSession(sessionID: sessionID) }
    }

    func pauseGoal() async {
        await goalRequest { client, sessionID in _ = try await client.pauseGoal(sessionID: sessionID) }
    }

    func resumeGoal() async {
        await goalRequest { client, sessionID in _ = try await client.resumeGoal(sessionID: sessionID) }
    }

    func clearGoal() async {
        await goalRequest { client, sessionID in try await client.clearGoal(sessionID: sessionID) }
    }

    func stopGoalPolling() {
        goalPollTask?.cancel()
        goalPollTask = nil
    }

    private func startGoalPolling() {
        guard goalPollTask == nil else { return }
        goalPollTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(5))
                guard !Task.isCancelled, let self else { return }
                await self.refreshGoal()
            }
        }
    }

    private func goalRequest(_ request: (CloudAPIClient, String) async throws -> Void) async {
        guard let client = cloudClient, let sessionID = goalSessionID else { return }
        do {
            try await request(client, sessionID)
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
        await refreshGoal()
    }

    private func postGoalNotice(_ message: String) {
        session.notices.append(Notice(message: message))
    }

    /// Absolute URL for a transcript image path returned by the Cloud API.
    func transcriptImageURL(_ path: String) -> URL? {
        cloudClient?.absoluteURL(forPath: path)
    }
}
