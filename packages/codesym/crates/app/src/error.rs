use codesym_core::CoreError;
use thiserror::Error;

#[derive(Debug, Error)]
pub enum AppError {
    #[error("경로 보호 위반: 루트 밖이거나 허용되지 않는 경로입니다 ('{0}')")]
    PathEscape(String),

    #[error("비밀 파일 보호 규칙에 의해 접근이 거부되었습니다 ('{0}')")]
    SecretBlocked(String),

    #[error("파일을 찾을 수 없습니다: '{0}'")]
    FileNotFound(String),

    #[error("파일 크기 또는 바이너리 제한을 초과했습니다: '{0}'")]
    FileUnsupported(String),

    #[error("설정 파일 오류: {0}")]
    Config(String),

    #[error("인덱싱 대기 시간({timeout_ms}ms)을 초과했습니다 (진행률: {done}/{total} 파일)")]
    IndexTimeout {
        timeout_ms: u64,
        done: usize,
        total: usize,
    },

    #[error("입출력 오류: {0}")]
    Io(#[from] std::io::Error),

    #[error(transparent)]
    Core(#[from] CoreError),
}
