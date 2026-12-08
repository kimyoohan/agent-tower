use thiserror::Error;

#[derive(Debug, Error)]
pub enum CoreError {
    #[error("잘못된 글로브 패턴입니다 ('{pattern}'): {reason}")]
    InvalidGlob { pattern: String, reason: String },

    #[error("잘못된 정규식 패턴입니다 ('{pattern}'): {reason}")]
    InvalidRegex { pattern: String, reason: String },

    #[error("지원하지 않는 심볼 종류입니다: '{0}'")]
    UnknownSymbolKind(String),

    #[error("지원하지 않는 언어 식별자입니다: '{0}'")]
    UnknownLanguage(String),
}
