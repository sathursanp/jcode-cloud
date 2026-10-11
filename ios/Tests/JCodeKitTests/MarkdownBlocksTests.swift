import Testing

@testable import JCodeKit

private func item(_ text: String, checked: Bool? = nil, children: [MarkdownListItem] = [], number: Int? = nil) -> MarkdownListItem {
    MarkdownListItem(text: text, checked: checked, children: children, number: number)
}

@Test func markdownHeadingLevelsClampToThree() {
    let blocks = MarkdownBlocks.parse("# One\n## Two\n### Three\n#### Four")
    #expect(blocks == [
        .heading(level: 1, text: "One"),
        .heading(level: 2, text: "Two"),
        .heading(level: 3, text: "Three"),
        .heading(level: 3, text: "Four"),
    ])
}

@Test func markdownParagraphKeepsSoftBreaksAndSplitsOnBlankLine() {
    let blocks = MarkdownBlocks.parse("line one\nline two\n\nnext")
    #expect(blocks == [.paragraph("line one\nline two"), .paragraph("next")])
}

@Test func markdownBulletListAcceptsDashStarAndPlus() {
    let blocks = MarkdownBlocks.parse("- a\n* b\n+ c")
    #expect(blocks == [.list(ordered: false, items: [item("a"), item("b"), item("c")])])
}

@Test func markdownNumberedListPreservesNumbers() {
    let blocks = MarkdownBlocks.parse("1. one\n2) two\n7. seven")
    #expect(blocks == [.list(ordered: true, items: [
        item("one", number: 1),
        item("two", number: 2),
        item("seven", number: 7),
    ])])
}

@Test func markdownNestedListByIndent() {
    let blocks = MarkdownBlocks.parse("- a\n  - a1\n    - a1x\n- b")
    let nested = item("a", children: [item("a1", children: [item("a1x")])])
    #expect(blocks == [.list(ordered: false, items: [nested, item("b")])])
}

@Test func markdownTaskItemsCheckedAndUnchecked() {
    let blocks = MarkdownBlocks.parse("- [ ] todo\n- [x] done\n- [X] also")
    #expect(blocks == [.list(ordered: false, items: [
        item("todo", checked: false),
        item("done", checked: true),
        item("also", checked: true),
    ])])
}

@Test func markdownMultilineQuote() {
    #expect(MarkdownBlocks.parse("> first\n> second") == [.quote("first\nsecond")])
}

@Test func markdownRulesFromDashStarUnderscore() {
    #expect(MarkdownBlocks.parse("---\n***\n___") == [.rule, .rule, .rule])
}

@Test func markdownTableWithTwoRows() {
    let markdown = "| Name | Qty |\n|:---|---:|\n| apples | 3 |\n| pears | 10 |"
    #expect(MarkdownBlocks.parse(markdown) == [
        .table(header: ["Name", "Qty"], rows: [["apples", "3"], ["pears", "10"]]),
    ])
}

@Test func markdownFencedCodeInsideListKeepsLanguageAndNumbers() {
    let markdown = "1. Install\n   ```swift\n   let x = 1\n   ```\n2. Run"
    #expect(MarkdownBlocks.parse(markdown) == [
        .list(ordered: true, items: [item("Install", number: 1)]),
        .code("let x = 1", language: "swift"),
        .list(ordered: true, items: [item("Run", number: 2)]),
    ])
}

@Test func markdownPlainTextIsSingleParagraph() {
    #expect(MarkdownBlocks.parse("Just some text.") == [.paragraph("Just some text.")])
}

@Test func markdownHashtagWithoutSpaceStaysParagraph() {
    #expect(MarkdownBlocks.parse("#hashtag") == [.paragraph("#hashtag")])
    #expect(MarkdownBlocks.parse("see #launch today") == [.paragraph("see #launch today")])
}

@Test func markdownUnclosedFenceRunsToEnd() {
    #expect(MarkdownBlocks.parse("```plan\nstep one") == [.code("step one", language: "plan")])
}
