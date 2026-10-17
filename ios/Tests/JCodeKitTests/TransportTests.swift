import Foundation
import Testing

@testable import JCodeKit

@Test func websocketUnauthorizedHandshakeIsMappedForConnectionRetryPolicy() {
    let url = URL(string: "wss://cloud.example/api/v2/gateway/ws")!
    let response = HTTPURLResponse(
        url: url, statusCode: 401, httpVersion: nil, headerFields: nil
    )!
    let mapped = URLSessionWebSocketTransport.mapTransportError(
        URLError(.cannotConnectToHost), response: response
    )
    #expect((mapped as? TransportError) == .unauthorized)
}

@Test func websocketNonUnauthorizedFailuresKeepTheirOriginalError() {
    let url = URL(string: "wss://cloud.example/api/v2/gateway/ws")!
    let response = HTTPURLResponse(
        url: url, statusCode: 503, httpVersion: nil, headerFields: nil
    )!
    let error = URLError(.timedOut)
    let mapped = URLSessionWebSocketTransport.mapTransportError(error, response: response)
    #expect((mapped as? URLError)?.code == .timedOut)
}
