use crate::handlers::{
    api_files_list, api_files_read, api_index_status, api_repo_roots, api_sym_defs, api_sym_find,
    api_sym_outline, api_sym_refs, api_text_grep,
};
use codesym_app::WorkspaceEngine;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ApiCallError {
    pub message: String,
    pub hint: String,
}

impl ApiCallError {
    pub fn new(message: impl Into<String>, hint: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            hint: hint.into(),
        }
    }
}

pub type ApiHandler = fn(&WorkspaceEngine, &[Value]) -> Result<Value, ApiCallError>;

pub struct ApiSpec {
    pub full_name: &'static str,
    pub namespace: &'static str,
    pub method: &'static str,
    pub ts_signature: &'static str,
    pub summary: &'static str,
    pub keywords: &'static [&'static str],
    pub example: &'static str,
    pub handler: ApiHandler,
}

pub const API_REGISTRY: &[ApiSpec] = &[
    ApiSpec {
        full_name: "repo.roots",
        namespace: "repo",
        method: "roots",
        ts_signature: "repo.roots(): Root[]",
        summary: "현재 인덱싱된 저장소 루트 목록(index, name, path)을 반환합니다.",
        keywords: &["repo", "roots", "root", "루트", "저장소", "경로", "폴더"],
        example: "repo.roots()",
        handler: api_repo_roots,
    },
    ApiSpec {
        full_name: "files.list",
        namespace: "files",
        method: "list",
        ts_signature: "files.list(opts?: { glob?: string; lang?: string; limit?: number }): FileInfo[]",
        summary: "인덱스에 포함된 소스 파일 목록을 글로브·언어 조건으로 조회합니다 (기본 limit 200).",
        keywords: &["files", "list", "glob", "파일", "목록", "탐색"],
        example: "files.list({ glob: '**/*.rs', lang: 'rust', limit: 50 })",
        handler: api_files_list,
    },
    ApiSpec {
        full_name: "files.read",
        namespace: "files",
        method: "read",
        ts_signature: "files.read(path: string, opts?: { start?: number; end?: number }): { path: string; start: number; end: number; total_lines: number; lines: string[] }",
        summary: "루트 기준 상대경로 파일의 지정 줄 범위를 읽습니다 (한 번에 최대 400줄, 비밀 파일 차단).",
        keywords: &["files", "read", "lines", "읽기", "본문", "소스", "줄"],
        example: "files.read('crates/core/src/lib.rs', { start: 1, end: 60 })",
        handler: api_files_read,
    },
    ApiSpec {
        full_name: "sym.find",
        namespace: "sym",
        method: "find",
        ts_signature: "sym.find(query: string, opts?: { kind?: string; lang?: string; path?: string; exact?: boolean; limit?: number }): Symbol[]",
        summary: "이름·접두사·부분 문자열 및 종류(kind)·언어(lang)·경로(path)로 심볼 정의를 검색합니다.",
        keywords: &[
            "sym",
            "find",
            "symbol",
            "search",
            "심볼",
            "검색",
            "함수",
            "구조체",
            "클래스",
        ],
        example: "sym.find('parse', { kind: 'function', lang: 'rust', limit: 20 })",
        handler: api_sym_find,
    },
    ApiSpec {
        full_name: "sym.defs",
        namespace: "sym",
        method: "defs",
        ts_signature: "sym.defs(name: string, opts?: { lang?: string }): Symbol[]",
        summary: "정확한 심볼 이름(또는 Symbol.id)으로 정의 위치 목록을 조회합니다.",
        keywords: &["sym", "defs", "definition", "정의", "선언", "위치"],
        example: "sym.defs('WorkspaceEngine', { lang: 'rust' })",
        handler: api_sym_defs,
    },
    ApiSpec {
        full_name: "sym.refs",
        namespace: "sym",
        method: "refs",
        ts_signature: "sym.refs(nameOrId: string, opts?: { path?: string; limit?: number }): Ref[]",
        summary: "주석·문자열을 제외한 이름 기반 참조(호출·타입·임포트·식별자)와 신뢰도(high/medium/low)를 조회합니다.",
        keywords: &[
            "sym",
            "refs",
            "references",
            "callers",
            "참조",
            "호출처",
            "사용처",
        ],
        example: "sym.refs('find_symbols', { limit: 50 })",
        handler: api_sym_refs,
    },
    ApiSpec {
        full_name: "sym.outline",
        namespace: "sym",
        method: "outline",
        ts_signature: "sym.outline(path: string): OutlineSymbol[]",
        summary: "한 파일의 중첩 심볼 개요 트리(구조체·클래스·트레이트·모듈과 하위 메서드/필드)를 반환합니다.",
        keywords: &[
            "sym",
            "outline",
            "tree",
            "structure",
            "개요",
            "구조",
            "목차",
        ],
        example: "sym.outline('crates/core/src/model.rs')",
        handler: api_sym_outline,
    },
    ApiSpec {
        full_name: "text.grep",
        namespace: "text",
        method: "grep",
        ts_signature: "text.grep(pattern: string, opts?: { regex?: boolean; glob?: string; limit?: number }): Hit[]",
        summary: "인덱싱된 텍스트 파일에서 문자열 또는 정규식 패턴이 나타나는 줄·열을 검색합니다.",
        keywords: &[
            "text",
            "grep",
            "regex",
            "pattern",
            "텍스트",
            "문자열",
            "정규식",
        ],
        example: "text.grep('SymbolId', { regex: false, glob: '**/*.rs', limit: 30 })",
        handler: api_text_grep,
    },
    ApiSpec {
        full_name: "index.status",
        namespace: "index",
        method: "status",
        ts_signature: "index.status(): { files: number; symbols: number; built_at: string; stale_files: number; parse_errors: number; cache_reused_files: number; version: string }",
        summary: "현재 인덱스의 파일 수, 심볼 수, KST 생성 시각, 변경 대기 파일 수, 파싱 오류 수를 반환합니다.",
        keywords: &[
            "index",
            "status",
            "health",
            "stats",
            "상태",
            "통계",
            "인덱스",
        ],
        example: "index.status()",
        handler: api_index_status,
    },
];

pub fn find_api_spec(full_name: &str) -> Option<&'static ApiSpec> {
    API_REGISTRY.iter().find(|s| s.full_name == full_name)
}

pub fn generate_dts() -> String {
    let mut out = String::from(
        "// codesym Boa JS Sandbox TypeScript Declarations (Read-Only)\n\
         type SymbolKind = 'function' | 'method' | 'struct' | 'class' | 'enum' | 'trait' | 'interface' | 'type' | 'const' | 'var' | 'module' | 'field' | 'macro';\n\
         type Language = 'rust' | 'python' | 'typescript' | 'javascript' | 'go' | 'other';\n\
         type Precision = 'ast' | 'syntax' | 'lexical';\n\
         type RefRole = 'call' | 'type' | 'import' | 'ident';\n\
         type Confidence = 'high' | 'medium' | 'low';\n\
         interface Root { index: number; name: string; path: string; }\n\
         interface FileInfo { path: string; lang: Language; size_bytes: number; line_count: number; symbol_count: number; precision: Precision; }\n\
         interface Symbol { id: string; name: string; kind: SymbolKind; lang: Language; path: string; line: number; col: number; end_line: number; container: string | null; signature: string; precision: Precision; }\n\
         interface OutlineSymbol extends Symbol { children?: OutlineSymbol[]; }\n\
         interface Ref { path: string; line: number; col: number; line_text: string; role: RefRole; confidence: Confidence; }\n\
         interface Hit { path: string; line: number; col: number; line_text: string; }\n\n",
    );
    for spec in API_REGISTRY {
        out.push_str("// ");
        out.push_str(spec.summary);
        out.push('\n');
        out.push_str("declare function ");
        out.push_str(&spec.ts_signature.replace('.', "_"));
        out.push_str("; // call as: ");
        out.push_str(spec.example);
        out.push('\n');
    }
    out
}

pub fn search_api(query: &str, limit: usize) -> Value {
    let q = query.trim().to_lowercase();
    let lim = if limit == 0 { 10 } else { limit.min(50) };

    if q.is_empty() {
        let items: Vec<Value> = API_REGISTRY.iter().take(lim).map(spec_to_json).collect();
        return json!({
            "total": API_REGISTRY.len(),
            "matched": items.len(),
            "apis": items,
            "dts": generate_dts(),
        });
    }

    let tokens: Vec<&str> = q
        .split(|c: char| c.is_whitespace() || c == '.' || c == ',' || c == '/')
        .filter(|t| !t.is_empty())
        .collect();

    let mut scored: Vec<(u32, &ApiSpec)> = Vec::new();
    for spec in API_REGISTRY {
        let mut sc = 0u32;
        for tok in &tokens {
            if spec.full_name == *tok || spec.method == *tok {
                sc += 100;
            } else if spec.full_name.contains(tok) || spec.namespace == *tok {
                sc += 50;
            } else if spec.keywords.iter().any(|k| k.to_lowercase().contains(tok)) {
                sc += 30;
            } else if spec.summary.to_lowercase().contains(tok)
                || spec.ts_signature.to_lowercase().contains(tok)
            {
                sc += 15;
            }
        }
        if sc > 0 {
            scored.push((sc, spec));
        }
    }
    scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.full_name.cmp(b.1.full_name)));
    let items: Vec<Value> = scored
        .into_iter()
        .take(lim)
        .map(|(_, s)| spec_to_json(s))
        .collect();

    json!({
        "total": API_REGISTRY.len(),
        "matched": items.len(),
        "apis": items,
    })
}

fn spec_to_json(spec: &ApiSpec) -> Value {
    json!({
        "name": spec.full_name,
        "signature": spec.ts_signature,
        "summary": spec.summary,
        "example": spec.example,
    })
}
