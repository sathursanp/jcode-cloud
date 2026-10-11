import Foundation
import Testing

@testable import JCodeKit

private func decodeWidgetPayload<T: Decodable>(_ type: T.Type, _ json: String) throws -> T {
    try JSONDecoder().decode(type, from: Data(json.utf8))
}

private func provider(name: String, windows: [String]) throws -> CloudUsageProvider {
    let windowJSON = windows.map { #"{"label":"\#($0)","percent_used":25,"percent_left":75}"# }
        .joined(separator: ",")
    return try decodeWidgetPayload(
        CloudUsageProvider.self,
        #"{"id":"\#(name)","name":"\#(name)","kind":"subscription","windows":[\#(windowJSON)]}"#
    )
}

/// Builds a token response with one by-provider row per day, labelled `label`.
private func tokensResponse(days: Int, providerLabel: String = "ChatGPT") throws -> CloudTokensResponse {
    let points = (0..<days).map { index -> String in
        let day = String(format: "2026-09-%02d", index + 1)
        let input = 100 * (index + 1)
        return #"{"day":"\#(day)","input":\#(input),"output":10,"cache_read":40,"turns":1,"by_provider":[{"label":"\#(providerLabel)","input":\#(input),"output":10,"cache_read":40,"turns":1}]}"#
    }
    .joined(separator: ",")
    return try decodeWidgetPayload(CloudTokensResponse.self, #"{"series":[\#(points)]}"#)
}

private func days(_ count: Int, input: Int = 10, output: Int = 0, cacheRead: Int = 0) -> [TokenDay] {
    (0..<count).map { index in
        TokenDay(
            day: String(format: "2026-09-%02d", index + 1),
            input: input,
            output: output,
            cacheRead: cacheRead,
            turns: 1
        )
    }
}

@Test func windowMatchesFiveHourAndWeeklyLabels() throws {
    let claude = try provider(name: "Claude", windows: ["5-hour window", "7-day window"])
    #expect(UsageWidgetModel.window(.fiveHour, in: claude)?.label == "5-hour window")
    #expect(UsageWidgetModel.window(.weekly, in: claude)?.label == "7-day window")

    let short = try provider(name: "Short", windows: ["5h", "Weekly"])
    #expect(UsageWidgetModel.window(.fiveHour, in: short)?.label == "5h")
    #expect(UsageWidgetModel.window(.weekly, in: short)?.label == "Weekly")

    let other = try provider(name: "Other", windows: ["Monthly credits"])
    #expect(UsageWidgetModel.window(.fiveHour, in: other) == nil)
    #expect(UsageWidgetModel.window(.weekly, in: other) == nil)
}

@Test func chartProviderIsOneWithoutFiveHourOrWeeklyWindow() throws {
    let zai = try provider(name: "Z.AI", windows: [])
    let deepseek = try provider(name: "DeepSeek", windows: [])
    let claude = try provider(name: "Claude", windows: ["5-hour window"])
    let weeklyOnly = try provider(name: "Weekly", windows: ["7-day window"])
    #expect(UsageWidgetModel.isChartProvider(zai))
    #expect(UsageWidgetModel.isChartProvider(deepseek))
    #expect(!UsageWidgetModel.isChartProvider(claude))
    #expect(!UsageWidgetModel.isChartProvider(weeklyOnly))
}

@Test func seriesForAllUsesPointTotals() throws {
    let response = try tokensResponse(days: 3)
    let all = UsageWidgetModel.series(for: nil, in: response)
    #expect(all.count == 3)
    #expect(all.map(\.day) == ["2026-09-01", "2026-09-02", "2026-09-03"])
    #expect(all[0].input == 100)
    #expect(all[0].output == 10)
    #expect(all[0].cacheRead == 40)
    #expect(all[0].turns == 1)
}

@Test func seriesForProviderMatchesLabelCaseInsensitively() throws {
    let response = try tokensResponse(days: 2, providerLabel: "ChatGPT")
    let matched = UsageWidgetModel.series(for: "chatgpt", in: response)
    #expect(matched.count == 2)
    #expect(matched[1].input == 200)
    #expect(matched[1].inputPlusOutput == 210)
}

@Test func seriesForUnknownProviderIsZeroedButKeepsEveryDay() throws {
    let response = try tokensResponse(days: 4, providerLabel: "other/openai-compatible")
    let unknown = UsageWidgetModel.series(for: "DeepSeek", in: response)
    #expect(unknown.count == 4)
    #expect(unknown.allSatisfy { $0.input == 0 && $0.output == 0 && $0.turns == 0 && $0.cacheRead == 0 })
    let all = UsageWidgetModel.series(for: nil, in: response)
    #expect(all.last?.inputPlusOutput == 410)
}

@Test func weekSlicingCoversOffsetsZeroThroughThreeAndBeyond() {
    let series = days(30)
    let current = UsageWidgetModel.week(series, offset: 0)
    #expect(current.count == 7)
    #expect(current.first?.day == "2026-09-24")
    #expect(current.last?.day == "2026-09-30")

    #expect(UsageWidgetModel.week(series, offset: 1).last?.day == "2026-09-23")
    #expect(UsageWidgetModel.week(series, offset: 2).first?.day == "2026-09-10")
    let oldest = UsageWidgetModel.week(series, offset: 3)
    #expect(oldest.count == 7)
    #expect(oldest.first?.day == "2026-09-03")
    #expect(oldest.last?.day == "2026-09-09")

    #expect(UsageWidgetModel.week(series, offset: 4).isEmpty)
    #expect(UsageWidgetModel.week(series, offset: 99).isEmpty)
    #expect(UsageWidgetModel.week(series, offset: -1).isEmpty)
    #expect(UsageWidgetModel.week([], offset: 0).isEmpty)
}

@Test func maxWeekOffsetFollowsFullWeeksAndNeverGoesNegative() {
    #expect(UsageWidgetModel.maxWeekOffset(days(30)) == 3)
    #expect(UsageWidgetModel.maxWeekOffset(days(6)) == 0)
    #expect(UsageWidgetModel.maxWeekOffset(days(7)) == 0)
    #expect(UsageWidgetModel.maxWeekOffset(days(14)) == 1)
    #expect(UsageWidgetModel.maxWeekOffset([]) == 0)
}

@Test func weekOverWeekDeltaHandlesMissingAndZeroPreviousWeeks() {
    let series = days(14, input: 10)
    // Current and previous weeks both total 70, so the change is 0 percent.
    #expect(UsageWidgetModel.weekOverWeekDelta(series, offset: 0) == 0)

    var grown = days(14, input: 10)
    for index in 7..<14 { grown[index].input = 20 }
    #expect(UsageWidgetModel.weekOverWeekDelta(grown, offset: 0) == 100)

    var shrunk = days(14, input: 10)
    for index in 7..<14 { shrunk[index].input = 5 }
    #expect(UsageWidgetModel.weekOverWeekDelta(shrunk, offset: 0) == -50)

    #expect(UsageWidgetModel.weekOverWeekDelta(days(7), offset: 0) == nil)
    #expect(UsageWidgetModel.weekOverWeekDelta(days(14, input: 0), offset: 0) == nil)
    #expect(UsageWidgetModel.weekOverWeekDelta(days(14), offset: 1) == nil)
}

@Test func compactFormatsTokenCounts() {
    #expect(UsageWidgetModel.compact(999) == "999")
    #expect(UsageWidgetModel.compact(1_000) == "1.0K")
    #expect(UsageWidgetModel.compact(3_400) == "3.4K")
    #expect(UsageWidgetModel.compact(1_200_000) == "1.2M")
}

@Test func cacheReadNeverEntersInputPlusOutput() {
    let day = TokenDay(day: "2026-09-30", input: 120, output: 30, cacheRead: 100, turns: 2)
    #expect(day.inputPlusOutput == 150)
    #expect(UsageWidgetModel.total([day, day]) == 300)
}

@Test func groupedProviderIsDetectedByGroupField() throws {
    let antigravity = try decodeWidgetPayload(
        CloudUsageProvider.self,
        #"{"id":"antigravity","name":"Antigravity","windows":[{"label":"Gemini weekly","percent_used":0,"percent_left":100,"group":"Gemini Models","window":"weekly"}]}"#
    )
    #expect(UsageWidgetModel.isGroupedProvider(antigravity))
    let claude = try provider(name: "Claude", windows: ["5-hour window", "7-day window"])
    #expect(!UsageWidgetModel.isGroupedProvider(claude))
}

@Test func groupedCaptionShortensGroupAndWindow() {
    func window(_ group: String?, _ kind: String?) -> CloudUsageWindow {
        CloudUsageWindow(label: "x", percentUsed: 0, percentLeft: 100, group: group, window: kind)
    }
    #expect(UsageWidgetModel.groupedCaption(window("Gemini Models", "weekly")) == "Gemini weekly")
    #expect(UsageWidgetModel.groupedCaption(window("Gemini Models", "5h")) == "Gemini 5-hour")
    #expect(UsageWidgetModel.groupedCaption(window("Claude and GPT models", "weekly")) == "Claude/GPT weekly")
    #expect(UsageWidgetModel.groupedCaption(window("Claude and GPT models", "5h")) == "Claude/GPT 5-hour")
    #expect(UsageWidgetModel.groupedCaption(window("Claude and GPT models", nil)) == "Claude/GPT")
    #expect(UsageWidgetModel.groupedCaption(window(nil, "5h")) == nil)
}

@Test func geminiGroupedWindowsMatchFiveHourAndWeeklyLabels() throws {
    let antigravity = try decodeWidgetPayload(
        CloudUsageProvider.self,
        #"{"id":"antigravity","name":"Antigravity","windows":[{"label":"Gemini 5-hour","percent_used":5,"percent_left":95,"group":"Gemini Models","window":"5h"},{"label":"Gemini weekly","percent_used":20,"percent_left":80,"group":"Gemini Models","window":"weekly"}]}"#
    )
    #expect(UsageWidgetModel.window(.fiveHour, in: antigravity)?.label == "Gemini 5-hour")
    #expect(UsageWidgetModel.window(.weekly, in: antigravity)?.label == "Gemini weekly")
    #expect(!UsageWidgetModel.isChartProvider(antigravity))
    #expect(UsageWidgetModel.isGroupedProvider(antigravity))
}
