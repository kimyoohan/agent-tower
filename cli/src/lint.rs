//! Deterministic Super-Prompt specification linter (`agent-tower lint`), zero I/O.

use serde::{Deserialize, Serialize};

/// Single rule evaluation result.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LintCheck {
    pub id: String,
    pub severity: String,
    pub passed: bool,
    pub detail: String,
}

/// Complete `prompt-lint` report.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LintReport {
    pub schema_version: u32,
    pub ok: bool,
    pub score: u32,
    pub passed_rules: usize,
    pub total_rules: usize,
    pub error_count: usize,
    pub warning_count: usize,
    pub checks: Vec<LintCheck>,
}

fn strip_fenced_blocks(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut in_fence = false;
    for line in text.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("```") || trimmed.starts_with("~~~") {
            in_fence = !in_fence;
            continue;
        }
        if !in_fence {
            out.push_str(line);
            out.push('\n');
        }
    }
    out
}

fn contains_any_ci(haystack_low: &str, needles: &[&'static str]) -> Option<&'static str> {
    needles
        .iter()
        .copied()
        .find(|n| haystack_low.contains(&n.to_ascii_lowercase()))
}

fn has_hardcoded_os_path(text: &str) -> bool {
    let bytes = text.as_bytes();
    for i in 0..bytes.len().saturating_sub(2) {
        if bytes[i].is_ascii_alphabetic()
            && bytes[i + 1] == b':'
            && (bytes[i + 2] == b'\\' || bytes[i + 2] == b'/')
        {
            let prev_ok = i == 0 || !(bytes[i - 1].is_ascii_alphanumeric() || bytes[i - 1] == b'_');
            if prev_ok {
                return true;
            }
        }
    }
    for prefix in ["/home/", "/Users/"] {
        if let Some(idx) = text.find(prefix) {
            let rest = &text[idx + prefix.len()..];
            if !rest.starts_with('<') && rest.contains('/') {
                return true;
            }
        }
    }
    false
}

fn has_past_prompt_reference(prose: &str) -> bool {
    for line in prose.lines() {
        let low = line.to_ascii_lowercase();
        let is_prohibition = [
            "금지",
            "않는다",
            "않습니다",
            "never",
            "do not",
            "must not",
            "exclude",
            "차단",
        ]
        .iter()
        .any(|kw| low.contains(kw));
        if is_prohibition {
            continue;
        }
        if low.contains("user-env.md") || (low.contains("prompts/") && low.contains(".md")) {
            return true;
        }
    }
    false
}

fn has_secret_token_prefix(text: &str) -> bool {
    if text.contains("-----BEGIN ") && text.contains("PRIVATE KEY-----") {
        return true;
    }
    ["ghp_", "github_pat_", "AKIA", "AIza"]
        .iter()
        .any(|p| text.contains(p))
}

/// Evaluates a generated Super-Prompt Markdown document against deterministic rules.
pub fn lint_prompt_text(raw: &str, strict: bool) -> LintReport {
    let text = raw.trim_start_matches('\u{feff}').replace("\r\n", "\n");
    let text = text.trim();
    let prose = strip_fenced_blocks(text);
    let prose_low = prose.to_ascii_lowercase();
    let full_low = text.to_ascii_lowercase();
    let mut checks: Vec<LintCheck> = Vec::with_capacity(11);

    let mut push = |id: &str, severity: &str, passed: bool, detail: String| {
        checks.push(LintCheck {
            id: id.to_string(),
            severity: severity.to_string(),
            passed,
            detail,
        });
    };

    let q_hit = contains_any_ci(
        &prose_low,
        &[
            "바로 실행할까요?",
            "진행할까요?",
            "시작할까요?",
            "채워 넣을 값",
            "받아야 할 값",
            "질문 리스트",
            "would you like me to proceed",
            "shall i continue",
            "fill in the blanks",
        ],
    );
    push(
        "no_question_list",
        "error",
        q_hit.is_none(),
        q_hit.map_or_else(
            || "ok".to_string(),
            |m| format!("disallowed pattern: '{m}'"),
        ),
    );

    let past = has_past_prompt_reference(&prose);
    push(
        "no_past_prompt_reference",
        "error",
        !past,
        if past {
            "references past prompts/*.md or user-env.md".to_string()
        } else {
            "ok".to_string()
        },
    );

    let bad_path = has_hardcoded_os_path(text);
    push(
        "no_hardcoded_machine_paths",
        "error",
        !bad_path,
        if bad_path {
            "found hardcoded OS drive or user home path".to_string()
        } else {
            "ok".to_string()
        },
    );

    let sec = has_secret_token_prefix(text);
    push(
        "no_fabricated_secrets",
        "error",
        !sec,
        if sec {
            "found secret token prefix or private key header".to_string()
        } else {
            "ok".to_string()
        },
    );

    let has_facts = contains_any_ci(
        &prose_low,
        &[
            "사실 범위",
            "기본 가정",
            "(가정)",
            "[가정]",
            "확인 불가",
            "fact scope",
            "[assumption]",
            "assumption",
            "unconfirmed",
        ],
    )
    .is_some();
    push(
        "fact_and_assumption_block",
        "error",
        has_facts,
        if has_facts {
            "ok".to_string()
        } else {
            "missing facts vs. [Assumption]/Unconfirmed scope".to_string()
        },
    );

    let has_anchor = contains_any_ci(
        &prose_low,
        &[
            "품질 앵커",
            "품질 기준",
            "합격 기준",
            "quality anchor",
            "acceptance criteria",
        ],
    )
    .is_some();
    push(
        "has_quality_anchor",
        "error",
        has_anchor,
        if has_anchor {
            "ok".to_string()
        } else {
            "missing quality anchor or acceptance bar".to_string()
        },
    );

    let has_anti = contains_any_ci(
        &prose_low,
        &[
            "이렇게 되면 안",
            "금지 목록",
            "금지 패턴",
            "anti-pattern",
            "must not",
            "forbidden",
        ],
    )
    .is_some();
    push(
        "has_anti_patterns",
        "error",
        has_anti,
        if has_anti {
            "ok".to_string()
        } else {
            "missing anti-patterns / forbidden list".to_string()
        },
    );

    let has_ver = contains_any_ci(
        &full_low,
        &[
            "검수 루프",
            "검수 방법",
            "검증 방법",
            "통과 조건",
            "verification",
            "cargo test",
            "unittest",
            "pytest",
        ],
    )
    .is_some();
    push(
        "has_verification_loop",
        "error",
        has_ver,
        if has_ver {
            "ok".to_string()
        } else {
            "missing executable verification loop".to_string()
        },
    );

    let h1 = prose.lines().filter(|l| l.starts_with("# ")).count();
    let h2 = prose.lines().filter(|l| l.starts_with("## ")).count();
    push(
        "has_structured_headings",
        "error",
        h1 >= 1 && h2 >= 3,
        format!("h1={h1}, h2={h2}"),
    );

    let len_ok = text.chars().count() >= 120;
    push(
        "appropriate_length",
        "error",
        len_ok,
        format!("{} chars", text.chars().count()),
    );

    let filler = contains_any_ci(
        &prose_low,
        &[
            "강력하고 유연한",
            "깔끔하고 직관적인",
            "powerful and flexible",
            "clean and user-friendly",
        ],
    );
    push(
        "no_vague_filler_only",
        "warning",
        filler.is_none(),
        filler.map_or_else(|| "ok".to_string(), |m| format!("generic filler: '{m}'")),
    );

    let error_count = checks
        .iter()
        .filter(|c| !c.passed && c.severity == "error")
        .count();
    let warning_count = checks
        .iter()
        .filter(|c| !c.passed && c.severity == "warning")
        .count();
    let passed_rules = checks.iter().filter(|c| c.passed).count();
    let total_rules = checks.len();
    let score = ((passed_rules * 100) / total_rules.max(1)) as u32;
    let ok = error_count == 0 && (!strict || warning_count == 0);

    LintReport {
        schema_version: 1,
        ok,
        score,
        passed_rules,
        total_rules,
        error_count,
        warning_count,
        checks,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn valid_spec_passes_and_question_list_fails() {
        let good = "# Spec\n\n## 0. Fact Scope & Assumptions\n- [Assumption] Standard env.\n\n## 1. Quality Anchor\nProduction CLI.\n\n## 2. Anti-Patterns\nMust not hardcode paths.\n\n## 3. Verification Loop\nRun cargo test.\n";
        let r = lint_prompt_text(good, false);
        assert!(r.ok, "checks={:?}", r.checks);

        let bad = format!("{good}\n바로 실행할까요?\n");
        let rb = lint_prompt_text(&bad, false);
        assert!(!rb.ok);
        assert!(rb.error_count >= 1);
    }
}
