//! Pure symbol model, in-memory index, and query engine.
//! No filesystem, network, clock, or environment variable access is allowed in this crate.

pub mod error;
pub mod glob;
pub mod index;
pub mod model;
pub mod query;

pub use error::CoreError;
pub use index::{CodeIndex, ParsedFile};
pub use model::{
    Confidence, FileInfo, GrepHit, IndexStatus, Language, OutlineSymbol, Precision, RefRecord,
    RefRole, RootInfo, SymbolId, SymbolKind, SymbolRecord, TokenOccurrence,
};
pub use query::{FileListOptions, FindOptions, GrepOptions, RefOptions};
