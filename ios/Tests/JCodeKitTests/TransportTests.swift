import Foundation
import Testing

@testable import JCodeKit

@Test func websocketAuthenticationAddsTokenAndPreservesOtherQueryItems() {
    let url = URL(string: "wss://cloud.example/ws?source=mobile")!
    let authenticated = URLSessionWebSocketTransport.authenticatedURL(
        url: url, authToken: "secret token"
    )
    let query = URLComponents(url: authenticated, resolvingAgainstBaseURL: false)?.queryItems ?? []
    #expect(query.first(where: { $0.name == "source" })?.value == "mobile")
    #expect(query.first(where: { $0.name == "token" })?.value == "secret token")
}

@Test func websocketAuthenticationDoesNotReplaceAnExistingToken() {
    let url = URL(string: "wss://cloud.example/ws?token=existing")!
    let authenticated = URLSessionWebSocketTransport.authenticatedURL(
        url: url, authToken: "new-token"
    )
    let query = URLComponents(url: authenticated, resolvingAgainstBaseURL: false)?.queryItems ?? []
    #expect(query.filter { $0.name == "token" }.count == 1)
    #expect(query.first(where: { $0.name == "token" })?.value == "existing")
}

@Test func websocketUnauthorizedHandshakeIsMappedForConnectionRetryPolicy() {
    let url = URL(string: "wss://cloud.example/ws")!
    let response = HTTPURLResponse(
        url: url, statusCode: 401, httpVersion: nil, headerFields: nil
    )!
    let mapped = URLSessionWebSocketTransport.mapTransportError(
        URLError(.cannotConnectToHost), response: response
    )
    #expect((mapped as? TransportError) == .unauthorized)
}

@Test func websocketNonUnauthorizedFailuresKeepTheirOriginalError() {
    let url = URL(string: "wss://cloud.example/ws")!
    let response = HTTPURLResponse(
        url: url, statusCode: 503, httpVersion: nil, headerFields: nil
    )!
    let error = URLError(.timedOut)
    let mapped = URLSessionWebSocketTransport.mapTransportError(error, response: response)
    #expect((mapped as? URLError)?.code == .timedOut)
}
