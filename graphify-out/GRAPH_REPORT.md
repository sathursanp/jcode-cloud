# Graph Report - jcode-ui-v2  (2026-09-27)

## Corpus Check
- 167 files · ~116,674 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 7 file(s) not represented in the graph (top: (none) 3, .plist 1, .xcprivacy 1)

## Summary
- 2370 nodes · 5136 edges · 111 communities (97 shown, 10 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 329 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `11153eba`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- SessionState
- CodingKeys
- models.py
- storage.py
- CloudAPIClient
- write_snapshot
- tokens.py
- AppModel
- Sendable
- api.ts
- brain.py
- ChatWorkspace.tsx
- usage.py
- ServerCredential
- .value
- react
- UITarget
- ui_matrix.py
- GatewayWebSocket
- .mono
- StatusPill
- AppTab
- sessions.py
- mock_gateway.py
- ServerEvent
- engine.py
- use-session-chat.ts
- CategoryScore
- JCodeKit
- TranscriptEntry
- use-gateway.ts
- test_sessions.py
- TranscriptView
- create_app
- cloud_contract_smoke_test.py
- Gateway
- .decode
- Context
- GraphViewer.tsx
- components.json
- ScannerViewController
- Connection
- hex_to_rgb
- DashboardPanels.swift
- compilerOptions
- String
- Request
- simplicity.py
- mine_usage
- Composer
- ai_patterns.py
- SessionActionRequest
- test_create_session_uses_default_title_and_is_immediately_loadable
- MarkdownText
- GraphsView
- user_model.py
- touch_targets.py
- Editor.tsx
- package.json
- write_session
- AdditionalKeys
- Category taxonomy (what matters, perceived UX first)
- layout.tsx
- dependencies
- ModelEffortPickerSheet
- GraphCanvasView
- BrainDetailView
- space_efficiency.py
- test_session_action_client_op_id_deduplicates_and_conflicts
- ui_lint.py
- ChatMarkdown.tsx
- consistency.py
- contrast.py
- devDependencies
- HistoryMessage
- jcode UI v2
- Reader.tsx
- SwarmInspector.tsx
- iOS E2E Test Harness
- context.py
- test_session_message_dispatch_is_serialized_per_session
- accessibility.py
- graphs.py
- _meta_revision
- Jcode Cloud iOS production checklist
- HistoryPayload
- View
- jcode TUI log schema (for grounding the user model in real usage)
- eslint.config.mjs
- next
- deploy-ui.sh
- perform_session_action
- tailnet_request_guard
- .encode
- Jcode Cloud for iOS
- check_production.sh
- AI-Slop / Design-Authenticity Research (benchmark source)
- ConnectionBanner
- scripts
- api/__init__.py
- run_e2e.sh
- web/README.md
- install-ios-mac.sh
- Package.swift
- interaction/__init__.py
- postcss.config.mjs
- Counts

## God Nodes (most connected - your core abstractions)
1. `CodingKeys` - 135 edges
2. `AppModel` - 96 edges
3. `SessionState` - 55 edges
4. `create_app()` - 52 edges
5. `ServerEvent` - 46 edges
6. `run()` - 46 edges
7. `Context` - 45 edges
8. `event()` - 44 edges
9. `CategoryScore` - 40 edges
10. `make_unavailable()` - 34 edges

## Surprising Connections (you probably didn't know these)
- `test_session_action_request_rejects_more_than_eight_images()` --uses--> `SessionActionRequest`  [INFERRED]
  api/tests/test_api.py → api/models.py
- `.maximum` --references--> `CloudTokenSeriesPoint`  [INFERRED]
  ios/Sources/JCodeMobile/Views/DashboardPanels.swift → ios/Sources/JCodeKit/CloudModels.swift
- `.providers` --references--> `CloudModelOption`  [INFERRED]
  ios/Sources/JCodeMobile/Views/ModelEffortPickerSheet.swift → ios/Sources/JCodeKit/CloudModels.swift
- `.visibleNodes` --references--> `CloudGraphNode`  [INFERRED]
  ios/Sources/JCodeMobile/Views/GraphCanvasView.swift → ios/Sources/JCodeKit/CloudModels.swift
- `.communities` --references--> `CloudGraphNode`  [INFERRED]
  ios/Sources/JCodeMobile/Views/GraphsView.swift → ios/Sources/JCodeKit/CloudModels.swift

## Import Cycles
- None detected.

## Communities (111 total, 10 thin omitted)

### Community 0 - "SessionState"
Cohesion: 0.11
Nodes (51): SessionState, .hasPendingInterrupts, UInt64, UUID, ackDoesNotMarkProcessing(), backgroundCompactionIsSilent(), cancelledQueuedInterruptsRemovesOptimisticBubbles(), clearedConversationWipesTranscriptButKeepsSession() (+43 more)

### Community 1 - "CodingKeys"
Cohesion: 0.02
Nodes (99): CodingKeys, action, alive, aliveCount, available, byProvider, cacheCreation, cacheRead (+91 more)

### Community 2 - "models.py"
Cohesion: 0.14
Nodes (30): APIModel, CreateSessionRequest, CreateSessionResponse, GatewayTokenResponse, HealthResponse, MessagePage, ModelOption, ModelsResponse (+22 more)

### Community 3 - "storage.py"
Cohesion: 0.06
Nodes (67): _counter(), import_baseline(), import_mac_baseline(), _minmax(), Any, Usage-baseline import with provenance and high-water floor semantics. Mirrors…, Import the Mac usage file from the configured path (fixture-overridable)., Component-wise high water; clamps are defensive against bad fixtures. (+59 more)

### Community 4 - "CloudAPIClient"
Cohesion: 0.06
Nodes (44): FoundationNetworking, CloudAPIClient, CloudAPIError, .errorDescription, httpError, invalidResponse, invalidURL, staleRevision (+36 more)

### Community 5 - "write_snapshot"
Cohesion: 0.11
Nodes (20): meta_for(), Path, Session file in the layout jcode writes. Summary fields sit either side of the…, Parent session with a linked worker, a spawn-only worker and a legacy child., `recent_sessions` rows as jcode's session metadata database holds them., test_session_list_matches_a_full_load_for_every_reader(), test_session_list_parses_snapshots_but_never_transcripts(), recording_load() (+12 more)

### Community 6 - "tokens.py"
Cohesion: 0.08
Nodes (47): duplicate_rollup(), _empty_token_cache(), _patch_token_sources(), fixture, Patch the snapshot inputs so `scans` counts real recomputes., _state(), test_concurrent_calls_trigger_a_single_recompute(), test_get_tokens_deduplicates_identical_deepseek_rows() (+39 more)

### Community 7 - "AppModel"
Cohesion: 0.06
Nodes (35): App, AppModel, .isConnected, .brainBacklinks, .brainPages, .brainSearchResults, .cloudClient, .cloudError (+27 more)

### Community 8 - "Sendable"
Cohesion: 0.18
Nodes (50): Codable, Equatable, Identifiable, CloudBrainPage, .id, CloudBrainPageSummary, .id, CloudBrainSearchResult (+42 more)

### Community 9 - "api.ts"
Cohesion: 0.06
Nodes (45): BrainPage(), browserUrl(), EditorMode, EditorProps, errorMessage(), groupPages(), hasUnsavedDraft(), pageTitle() (+37 more)

### Community 10 - "brain.py"
Cohesion: 0.10
Nodes (40): backlinks(), _clean_tag(), _compact_snippet(), _content_revision(), _decode_path(), _frontmatter_tags(), graph(), _index_connection() (+32 more)

### Community 11 - "ChatWorkspace.tsx"
Cohesion: 0.09
Nodes (36): blobToDataUrl(), buildContinuePrompt(), buildPlanPrompt(), canvasBlob(), ChatWorkspace(), ComposerAttachment, ComposerImage, dataUrlToImage() (+28 more)

### Community 12 - "usage.py"
Cohesion: 0.10
Nodes (30): test_jcode_subprocess_always_gets_runtime_dir(), FakeClient, FakeResponse, test_percent_left_is_clamped_like_the_old_dashboard(), test_provider_fallback_preserves_last_used_and_removes_local_spend(), test_zai_fetch_without_key_falls_back_without_network(), test_zai_key_resolution_absent_when_env_and_file_missing(), test_zai_quota_maps_windows_and_remaining_percentage() (+22 more)

### Community 13 - "ServerCredential"
Cohesion: 0.09
Nodes (23): Date, CodingKeys, cloudPort, host, pairedAt, port, serverName, serverVersion (+15 more)

### Community 14 - ".value"
Cohesion: 0.12
Nodes (5): timestamp, KeyedDecodingContainer, Decoder, T, Key

### Community 15 - "react"
Cohesion: 0.10
Nodes (29): react, CountUp(), CountUpProps, PanelError(), PanelProps, PanelSkeleton(), SessionRow(), SessionsPanel() (+21 more)

### Community 16 - "UITarget"
Cohesion: 0.09
Nodes (36): Geometry of a tappable control, in points (44pt is Apple's HIG minimum).…, UITarget, _as_jsonable(), assumptions(), build_ui_map(), build_ui_map_from_screenshot(), _chat_targets(), _default_source_root() (+28 more)

### Community 17 - "ui_matrix.py"
Cohesion: 0.10
Nodes (34): _app_bg_frac(), boot(), build_app(), device_scale(), main(), measure_first_frame(), print_table(), Fraction of pixels close to the app background color (0..1). (+26 more)

### Community 18 - "GatewayWebSocket"
Cohesion: 0.12
Nodes (19): create_session(), _gateway_action_request(), _gateway_connect(), _gateway_error(), _gateway_history(), _gateway_subscribe(), _gateway_url(), GatewayError (+11 more)

### Community 19 - ".mono"
Cohesion: 0.07
Nodes (46): ButtonStyle, Font, Image, .body, .body, Hairline, .body, PressableButtonStyle (+38 more)

### Community 20 - "StatusPill"
Cohesion: 0.08
Nodes (29): EdgeInsets, EnvironmentKey, BannerStrip, .body, Color, CompactEdgePads, CompactEdgePadsKey, DismissButton (+21 more)

### Community 21 - "AppTab"
Cohesion: 0.10
Nodes (18): Binding, CaseIterable, AppTab, brain, chat, dashboard, graphs, .id (+10 more)

### Community 22 - "sessions.py"
Cohesion: 0.08
Nodes (49): read_gateway_token(), _active_pid(), _block_text(), _contains_nested_swarm(), _content_blocks(), _created_at(), _decode_cursor(), derive_last_active() (+41 more)

### Community 23 - "mock_gateway.py"
Cohesion: 0.10
Nodes (28): chunk_text(), encode_control_frame(), encode_text_frame(), GatewayState, handle_connection(), handle_request(), history_payload(), http_response() (+20 more)

### Community 24 - "ServerEvent"
Cohesion: 0.06
Nodes (34): ServerEvent, ack, availableModelsUpdated, compaction, compactResult, connectionPhase, done, error (+26 more)

### Community 25 - "engine.py"
Cohesion: 0.14
Nodes (27): action_cost(), _effective_width(), _euclidean(), fitts_time(), Price a single user Action in SECONDS (KLM/TLM operators + Fitts' law). This…, Price one ``Action`` in seconds with a per-operator + Fitts + response…, Fitts' law touch movement time in seconds: ``a + b * log2(D/W + 1)``.…, W along the movement axis (see module docstring: conservative proxy). (+19 more)

### Community 26 - "use-session-chat.ts"
Cohesion: 0.12
Nodes (30): activeToolCall(), appendNewerMessages(), appendOrUpdateAssistant(), asText(), CachedChat, ChatConnection, ChatState, detailCache (+22 more)

### Community 27 - "CategoryScore"
Cohesion: 0.13
Nodes (22): Scorer A. content_safety - nothing clipped, overflowing, or hidden. Efficient…, score(), Scorer A. information_density - useful content vs. chrome. Space efficiency…, Empty scenario: grade chrome leanness, not transcript density., score(), _score_empty_state(), B. interaction_cost - expected interaction cost, in real seconds (HCI-…, score() (+14 more)

### Community 28 - "JCodeKit"
Cohesion: 0.09
Nodes (17): Foundation, name, ChatView, .entries, .showConnectionBanner, .workerTitle, Bool, String (+9 more)

### Community 29 - "TranscriptEntry"
Cohesion: 0.09
Nodes (29): Kind, compaction, info, notification, LocalIntent, cancelledQueuedInterrupts, clearedConversation, dismissError (+21 more)

### Community 30 - "use-gateway.ts"
Cohesion: 0.13
Nodes (20): ToolCallPill(), ActivityPanel(), DashboardPage(), formatValue(), LiveGaugePanel(), Metric(), Panel(), SwarmPanel() (+12 more)

### Community 31 - "test_sessions.py"
Cohesion: 0.12
Nodes (27): _is_machine_user_message(), _normalize_transcript(), assert_probe_matches_full_load(), message_window(), parametrize, summary_fields(), test_batch_spawn_and_failed_tool_results_are_normalized(), test_batch_spawn_maps_multiple_worker_ids_to_nested_labels_in_order() (+19 more)

### Community 32 - "TranscriptView"
Cohesion: 0.23
Nodes (10): BottomDistanceKey, ScrollToBottomButton, Bool, CGFloat, String, Void, TranscriptView, .body (+2 more)

### Community 33 - "create_app"
Cohesion: 0.09
Nodes (21): create_app(), parametrize, test_create_session_and_action_routes_return_service_results(), test_gateway_token_error_keeps_500_and_no_store(), test_health_is_typed_json(), test_host_guard_allows_loopback_and_tailnet_hosts(), test_models_route_merges_configured_models_and_available_cli_routes(), test_models_route_uses_provider_config_and_human_labels() (+13 more)

### Community 34 - "cloud_contract_smoke_test.py"
Cohesion: 0.12
Nodes (32): api_json(), await_done(), check_gateway(), check_swift_sources(), ContractFailure, main(), check_brain_pages(), check_brain_search() (+24 more)

### Community 35 - "Gateway"
Cohesion: 0.09
Nodes (27): Hashable, .gateway, CloudURI, Gateway, .cloudBaseURL, .healthURL, .pairURL, .webSocketURL (+19 more)

### Community 36 - ".decode"
Cohesion: 0.13
Nodes (22): effort, model, decodesEffortAndCompactResponses(), decodesErrorAndStatus(), decodesHistoryPayload(), decodesServerLifecycleEvents(), decodesSessionEvents(), decodesStreamingEvents() (+14 more)

### Community 37 - "Context"
Cohesion: 0.15
Nodes (16): aggregate(), build_cells_from_matrix(), discover_scorers(), main(), Scorer discovery + reward aggregation. Finds every module under reward/scorers/…, Import every scorer module and return [(module)] that satisfy the contract., render(), score_cell() (+8 more)

### Community 38 - "GraphViewer.tsx"
Cohesion: 0.17
Nodes (18): react-force-graph-2d, GraphCanvas(), graphCommunities(), GraphCommunity, palette, CommunityFilter, endpointId(), filterGraph() (+10 more)

### Community 39 - "components.json"
Cohesion: 0.09
Nodes (22): aliases, components, hooks, lib, ui, utils, iconLibrary, menuAccent (+14 more)

### Community 40 - "ScannerViewController"
Cohesion: 0.14
Nodes (13): AVCaptureConnection, AVCaptureMetadataOutput, AVCaptureMetadataOutputObjectsDelegate, AVCaptureVideoPreviewLayer, AVFoundation, AVMetadataObject, QRScannerView, ScannerViewController (+5 more)

### Community 41 - "Connection"
Cohesion: 0.06
Nodes (45): AsyncStream, CheckedContinuation, Error, Configuration, Connection, ConnectionOutput, event, phase (+37 more)

### Community 42 - "hex_to_rgb"
Cohesion: 0.14
Nodes (20): hex_to_rgb(), _accent_palette(), _band(), _base_hue(), _distinct_radii(), _hsv(), ndarray, Scorer: F. styling. Grades aesthetic coherence & intent - "designed, not… (+12 more)

### Community 43 - "DashboardPanels.swift"
Cohesion: 0.18
Nodes (16): EmptyPanel, .body, MetricTile, PanelHeading, .body, SessionsPanel, Double, String (+8 more)

### Community 44 - "compilerOptions"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 45 - "String"
Cohesion: 0.28
Nodes (4): JSONObject, Any, Int, String

### Community 46 - "Request"
Cohesion: 0.11
Nodes (16): Request, cancel, cancelSoftInterrupts, clear, compact, getHistory, .id, message (+8 more)

### Community 47 - "simplicity.py"
Cohesion: 0.17
Nodes (17): _cardincard(), _container_depth(), _distinct_primitives(), _matching_brace(), _modifier_density(), _pixel_regions(), _primitive_total(), ndarray (+9 more)

### Community 48 - "mine_usage"
Cohesion: 0.18
Nodes (15): _default_profile(), _map_to_mobile(), mine_usage(), _normalize(), Ground the jcode-mobile user model in the user's REAL TUI usage logs. This…, Mined (or defaulted) user-behavior profile for the mobile ActionGraph.…, Build a literature-default profile so the engine runs on a fresh machine., Return weights normalized to sum 1.0 (stable order = MOBILE_ACTIONS). (+7 more)

### Community 49 - "Composer"
Cohesion: 0.24
Nodes (8): Composer, .canSend, .modelTokenInput, .modelTokenOutput, Bool, String, UInt64, Void

### Community 50 - "ai_patterns.py"
Cohesion: 0.18
Nodes (14): _gradient_region_frac(), _is_slop_color(), _penalty(), _purple_pixel_frac(), ndarray, Scorer: F. ai_patterns - anti "AI-slop" (higher score = LESS slop). This is the…, count over the free allowance, times per-hit weight, clamped to the cap., RGB in 0..255 -> (hue degrees, saturation 0..1, value 0..1). (+6 more)

### Community 51 - "SessionActionRequest"
Cohesion: 0.18
Nodes (8): Any, SessionActionRequest, SessionImageAttachment, test_session_action_request_accepts_bounded_jpeg_attachments(), test_session_action_request_rejects_per_image_and_aggregate_limits(), test_session_action_request_validates_client_op_id(), field_validator, model_validator

### Community 53 - "MarkdownText"
Cohesion: 0.24
Nodes (11): AttributedString, CodeBlock, MarkdownText, .body, .segments, PlanCardView, Segment, code (+3 more)

### Community 54 - "GraphsView"
Cohesion: 0.21
Nodes (9): String, GraphNodeDetailCard, GraphsView, .body, .communities, .filteredNodes, .nodes, String (+1 more)

### Community 55 - "user_model.py"
Cohesion: 0.18
Nodes (11): ActionGraph, A node: a UI context the user can be in (e.g. 'chat', 'settings_sheet')., A canonical user goal expressed as an ordered list of action ids. The engine…, The full user-behavior model., Task, UserState, build_user_model(), _flatten_targets() (+3 more)

### Community 56 - "touch_targets.py"
Cohesion: 0.21
Nodes (13): _band_controls(), _blobs(), find(), union(), _interactive_frame_dims(), ndarray, B. touch_targets - interactive controls >= 44x44pt with adequate spacing.…, Detect compact control candidates in one full-image band. Returns list of dicts… (+5 more)

### Community 57 - "Editor.tsx"
Cohesion: 0.15
Nodes (13): @codemirror/autocomplete, @codemirror/commands, @codemirror/lang-markdown, @codemirror/language, @codemirror/state, @codemirror/view, Editor, Editor() (+5 more)

### Community 58 - "package.json"
Cohesion: 0.14
Nodes (13): eslint, eslint-config-next, motion, react-dom, tailwindcss, @tailwindcss/postcss, @types/node, @types/react (+5 more)

### Community 59 - "write_session"
Cohesion: 0.09
Nodes (31): _file_stat_sig(), get_sessions(), _is_internal(), _load_session_file(), _probe_parent_id(), _probe_summary(), Leading members of a session snapshot, without parsing its transcript.…, Summary members a snapshot writes after its message array. They start at… (+23 more)

### Community 60 - "AdditionalKeys"
Cohesion: 0.29
Nodes (7): CodingKey, AdditionalKeys, communityName, counts, CountKeys, alive, total

### Community 61 - "Category taxonomy (what matters, perceived UX first)"
Cohesion: 0.15
Nodes (12): A. Space & density (weight 0.15) - "no wasted pixels", Aggregation, B. Ergonomics & interaction (weight 0.30) - "cheap to use", C. Visual clarity (weight 0.12) - "easy to parse", Category taxonomy (what matters, perceived UX first), D. Legibility & accessibility (weight 0.22) - "everyone can read it", E. Responsiveness (weight 0.09) - "feels instant", F. Design authenticity & craft (weight 0.12) - "designed, not generated" (+4 more)

### Community 62 - "layout.tsx"
Cohesion: 0.18
Nodes (7): ogl, metadata, viewport, Aurora(), AuroraProps, ControlRoomShell(), navigation

### Community 63 - "dependencies"
Cohesion: 0.15
Nodes (13): dependencies, @codemirror/autocomplete, @codemirror/commands, @codemirror/lang-markdown, @codemirror/language, @codemirror/state, @codemirror/view, motion (+5 more)

### Community 64 - "ModelEffortPickerSheet"
Cohesion: 0.22
Nodes (8): ModelEffortPickerSheet, .body, .effortPicker, .options, .providerPicker, .providers, .visibleOptions, String

### Community 65 - "GraphCanvasView"
Cohesion: 0.36
Nodes (7): CGPoint, CGSize, GraphCanvasView, .body, .visibleNodes, CGFloat, String

### Community 66 - "BrainDetailView"
Cohesion: 0.24
Nodes (7): String, BrainDetailView, .backlinks, .body, .page, String, .body

### Community 67 - "space_efficiency.py"
Cohesion: 0.38
Nodes (6): _longest_run(), ndarray, Reference scorer: A. space_efficiency. Grades how well the rendered UI uses the…, Empty scenario: a calm canvas with a clear affordance to start. Users landing…, score(), _score_empty_state()

### Community 69 - "ui_lint.py"
Cohesion: 0.35
Nodes (9): file_score(), is_token_file(), Issue, lint_file(), lint_root(), main(), Path, Design-system discipline linter for the jcode iOS SwiftUI sources. Screenshots… (+1 more)

### Community 70 - "ChatMarkdown.tsx"
Cohesion: 0.24
Nodes (6): ChatMarkdown(), CodeBlockProps, isBlockStart(), MarkdownBlockData, parseBlocks(), splitTableRow()

### Community 71 - "consistency.py"
Cohesion: 0.29
Nodes (9): _dominant_colors(), _margin_groups(), ndarray, Scorer: C. consistency. Grades design discipline from two angles and blends…, Count quantized colour buckets covering >0.4% of content pixels., Distinct clusters of per-row leftmost content edges (>2% of rows each)., Count raw colour + raw font literals outside Theme.swift., score() (+1 more)

### Community 72 - "contrast.py"
Cohesion: 0.27
Nodes (9): _contrast_ratio(), ndarray, _ramp(), Scorer: D. contrast. Grades WCAG text/background contrast on the *rendered*…, sRGB relative luminance per WCAG 2.x. Accepts (...,3) in 0..255., WCAG contrast ratio between two relative luminances., Map a contrast ratio onto 0..100: 1:1 -> 0, >=7:1 (AAA) -> 100., _relative_luminance() (+1 more)

### Community 73 - "devDependencies"
Cohesion: 0.20
Nodes (10): devDependencies, eslint, eslint-config-next, @eslint/eslintrc, tailwindcss, @tailwindcss/postcss, @types/node, @types/react (+2 more)

### Community 74 - "HistoryMessage"
Cohesion: 0.28
Nodes (6): HistoryMessage, ToolCallRecord, WireError, encodingFailed, invalidJSON, missingType

### Community 75 - "jcode UI v2"
Cohesion: 0.22
Nodes (8): Architecture, Configuration, Development, Install, jcode integration, jcode UI v2, Prerequisites, Production

### Community 76 - "Reader.tsx"
Cohesion: 0.42
Nodes (8): nextInlineMarker(), preprocessBrainMarkdown(), Reader(), ReaderProps, renderBlocks(), renderInline(), resolveWikilinkPath(), safeHref()

### Community 77 - "SwarmInspector.tsx"
Cohesion: 0.33
Nodes (7): PlanItem, planItems(), SwarmInspector(), SwarmInspectorProps, MetadataSeed, SessionTodoItem, SwarmWorkerSummary

### Community 78 - "iOS E2E Test Harness"
Cohesion: 0.25
Nodes (7): How auto-connect is seeded, iOS E2E Test Harness, Live Jcode Cloud contract, Measuring + improving the UI (efficiency reward), Pieces, Usage, Why this exists

### Community 79 - "context.py"
Cohesion: 0.32
Nodes (6): Context passed to every reward scorer. A scorer reads only what it needs from…, _content_bands(), _offgrid_padding_hits(), ndarray, Scorer: C. rhythm. Grades whether vertical spacing snaps to an 8pt grid (the…, score()

### Community 81 - "accessibility.py"
Cohesion: 0.38
Nodes (6): _count(), _icononly_buttons_without_label(), Scorer: D. accessibility. STATIC scorer over the SwiftUI source…, Count buttons whose visible content is an SF Symbol with no text/label.…, score(), Pattern

### Community 82 - "graphs.py"
Cohesion: 0.60
Nodes (4): graph_names(), graph_path(), read_graph(), test_gateway_graph_and_sessions_routes()

### Community 83 - "_meta_revision"
Cohesion: 0.33
Nodes (6): _meta_revision(), Opaque revision for a session metadata payload. `pid`/`alive` are excluded for…, Session/worker summary without the fields that flap between requests., Opaque revision for a list of session summaries. `pid`/`alive` are excluded on…, _summaries_revision(), _without_process_state()

### Community 84 - "Jcode Cloud iOS production checklist"
Cohesion: 0.33
Nodes (5): App and architecture, Build and install, Cloud connection, Jcode Cloud iOS production checklist, Store / release readiness

### Community 85 - "HistoryPayload"
Cohesion: 0.60
Nodes (4): HistoryPayload, UInt64, TokenTotals, TokenTotals

### Community 86 - "View"
Cohesion: 0.14
Nodes (19): Card, .body, Content, CloudTextFieldStyle, Content, View, PairingView, .autoConnectCard (+11 more)

### Community 87 - "jcode TUI log schema (for grounding the user model in real usage)"
Cohesion: 0.33
Nodes (5): Caveats (be honest in evidence), How to mine it (for log_mining.py), jcode TUI log schema (for grounding the user model in real usage), Structured EVENT types observed (3-day sample, by volume), User-action verbs (grep counts, 3-day sample)

### Community 88 - "eslint.config.mjs"
Cohesion: 0.33
Nodes (5): @eslint/eslintrc, compat, __dirname, eslintConfig, __filename

### Community 89 - "next"
Cohesion: 0.33
Nodes (3): next, apiOrigin, nextConfig

### Community 90 - "deploy-ui.sh"
Cohesion: 0.50
Nodes (4): API_ORIGIN, NODE_OPTIONS, deploy-ui.sh script, usage()

### Community 91 - "perform_session_action"
Cohesion: 0.07
Nodes (9): _action_payload_hash(), _get_session_dispatch_lock(), perform_session_action(), test_handoff_action_posts_label_and_returns_thread_url(), test_live_session_message_uses_gateway_background_not_transcript(), test_message_falls_back_to_persistent_gateway_delivery(), test_processing_session_message_uses_soft_interrupt(), test_session_mutations_leave_snapshot_and_journal_daemon_owned() (+1 more)

### Community 92 - "tailnet_request_guard"
Cohesion: 0.67
Nodes (3): tailnet_request_guard(), _host_header_hostname(), _is_allowed_hostname()

### Community 94 - "Jcode Cloud for iOS"
Cohesion: 0.40
Nodes (4): Build, test, and install from a Mac, Jcode Cloud for iOS, Local checks, One-tap Tailscale auto-connect

### Community 95 - "check_production.sh"
Cohesion: 0.60
Nodes (3): check(), check_production.sh script, skip()

### Community 96 - "AI-Slop / Design-Authenticity Research (benchmark source)"
Cohesion: 0.40
Nodes (4): AI-Slop / Design-Authenticity Research (benchmark source), Mapping to OUR SwiftUI app (how to measure), The AI-slop tells (what to penalize), What good (non-slop) looks like (what to reward)

### Community 97 - "ConnectionBanner"
Cohesion: 0.27
Nodes (10): ConnectionBanner, .body, .label, InlineActionButton, .body, QueuedInterruptChip, .body, Int (+2 more)

### Community 98 - "scripts"
Cohesion: 0.40
Nodes (5): scripts, build, dev, lint, start

### Community 101 - "web/README.md"
Cohesion: 0.50
Nodes (3): Deploy on Vercel, Getting Started, Learn More

### Community 102 - "install-ios-mac.sh"
Cohesion: 0.67
Nodes (3): PATH, install-ios-mac.sh script, usage()

## Knowledge Gaps
- **433 isolated node(s):** `PackageDescription`, `invalidResponse`, `.errorDescription`, `status`, `version` (+428 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 843 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **10 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Context` connect `Context` to `space_efficiency.py`, `consistency.py`, `contrast.py`, `hex_to_rgb`, `context.py`, `simplicity.py`, `accessibility.py`, `ai_patterns.py`, `.mono`, `touch_targets.py`, `CategoryScore`?**
  _High betweenness centrality (0.262) - this node is a cross-community bridge._
- **Why does `AppModel` connect `AppModel` to `SessionState`, `BrainDetailView`, `CloudAPIClient`, `Sendable`, `Connection`, `ServerCredential`, `.mono`, `AppTab`, `GraphsView`, `View`, `JCodeKit`, `TranscriptEntry`?**
  _High betweenness centrality (0.120) - this node is a cross-community bridge._
- **Why does `Task` connect `user_model.py` to `Connection`, `engine.py`?**
  _High betweenness centrality (0.065) - this node is a cross-community bridge._
- **Are the 10 inferred relationships involving `AppModel` (e.g. with `SessionState` and `JCodeMobileApp`) actually correct?**
  _`AppModel` has 10 INFERRED edges - model-reasoned connections that need verification._
- **Are the 22 inferred relationships involving `SessionState` (e.g. with `AppModel` and `.connect()`) actually correct?**
  _`SessionState` has 22 INFERRED edges - model-reasoned connections that need verification._
- **What connects `PackageDescription`, `invalidResponse`, `.errorDescription` to the rest of the system?**
  _433 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `SessionState` be split into smaller, more focused modules?**
  _Cohesion score 0.11312764670296431 - nodes in this community are weakly interconnected._