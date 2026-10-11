import Testing

@testable import JCodeKit

@Test func modelDisplayNameClaude() {
    let cases: [(String, String)] = [
        ("claude-fable-5", "Fable 5"),
        ("claude-fable-5-1", "Fable 5.1"),
        ("claude-opus-5-5", "Opus 5.5"),
        ("claude-opus-5", "Opus 5"),
        ("claude-sonnet-4-6", "Sonnet 4.6"),
        ("claude-haiku-4-5-20251001", "Haiku 4.5"),
        ("claude-opus-4-5-20251101", "Opus 4.5"),
        ("claude-sonnet-4-5-20250929", "Sonnet 4.5"),
        ("claude-opus-4-6-thinking", "Opus 4.6 Think"),
        ("claude-sonnet-4-6[1m]", "Sonnet 4.6 1M"),
    ]
    for (id, expected) in cases {
        #expect(ModelDisplayName.short(id) == expected, "\(id)")
        #expect(ModelDisplayName.parts(id).tier == nil, "\(id) has no tier")
    }
}

@Test func modelDisplayNameGPT() {
    let cases: [(String, String)] = [
        ("gpt-6-luna", "6 Luna"),
        ("gpt-6-sol", "6 Sol"),
        ("gpt-6-astra", "6 Astra"),
        ("gpt-6.1-sol", "6.1 Sol"),
        ("gpt-5.6-terra", "5.6 Terra"),
        ("gpt-5.6-luna", "5.6 Luna"),
        ("gpt-5.6-sol", "5.6 Sol"),
        ("gpt-5.5", "5.5"),
        ("gpt-5.6-pro[web]", "5.6 Pro Web"),
        ("gpt-reserve", "Reserve"),
        ("codex-auto-review", "Codex Review"),
    ]
    for (id, expected) in cases {
        #expect(ModelDisplayName.short(id) == expected, "\(id)")
    }
    let oss = ModelDisplayName.parts("gpt-oss-120b-medium")
    #expect(oss.name == "OSS 120B")
    #expect(oss.tier == "Medium")
}

@Test func modelDisplayNameGemini() {
    let high = ModelDisplayName.parts("gemini-3.8-flash-high")
    #expect(high.name == "Gemini 3.8 Flash")
    #expect(high.tier == "High")

    let tiered = ModelDisplayName.parts("gemini-3.8-flash-tiered")
    #expect(tiered.name == "Gemini 3.8 Flash")
    #expect(tiered.tier == "Tiered")

    let low = ModelDisplayName.parts("gemini-3.1-pro-low")
    #expect(low.name == "Gemini 3.1 Pro")
    #expect(low.tier == "Low")
}

@Test func modelDisplayNameGLM() {
    let cases: [(String, String)] = [
        ("glm-5.3-flashx", "GLM 5.3 FlashX"),
        ("glm-5.3-flash", "GLM 5.3 Flash"),
        ("glm-4.5-air", "GLM 4.5 Air"),
        ("glm-5-turbo", "GLM 5 Turbo"),
        ("glm-5.2", "GLM 5.2"),
    ]
    for (id, expected) in cases {
        #expect(ModelDisplayName.short(id) == expected, "\(id)")
    }
}

@Test func modelDisplayNameDeepSeek() {
    #expect(ModelDisplayName.short("deepseek-v4-pro") == "DeepSeek V4 Pro")
    #expect(ModelDisplayName.short("deepseek-flash") == "DeepSeek Flash")
}

@Test func modelDisplayNameStripsProviderPrefix() {
    #expect(ModelDisplayName.short("claude-oauth:claude-haiku-5-5") == "Haiku 5.5")
    #expect(ModelDisplayName.short("anthropic:claude-opus-5") == "Opus 5")
    #expect(ModelDisplayName.parts("zai:gemini-3.8-flash-high").tier == "High")
}

@Test func modelDisplayNameUnknownFallsBackToWords() {
    #expect(ModelDisplayName.short("mystery-model-x-large-v2-final") == "Mystery Model X")
    #expect(ModelDisplayName.short("tiny-one") == "Tiny One")
    #expect(ModelDisplayName.short("") == "")
    #expect(ModelDisplayName.parts("tiny-one").tier == nil)
}
