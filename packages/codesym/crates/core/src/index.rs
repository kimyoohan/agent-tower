use crate::model::{FileInfo, IndexStatus, Language, Precision, SymbolRecord, TokenOccurrence};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ParsedFile {
    pub path: String,
    pub lang: Language,
    pub size_bytes: u64,
    pub mtime_secs: u64,
    pub content_hash: String,
    pub line_count: usize,
    pub precision: Precision,
    pub had_parse_error: bool,
    pub imports: BTreeSet<String>,
    pub symbols: Vec<SymbolRecord>,
    pub tokens: Vec<TokenOccurrence>,
    #[serde(skip)]
    pub lines: Vec<String>,
}

impl ParsedFile {
    pub fn to_file_info(&self) -> FileInfo {
        FileInfo {
            path: self.path.clone(),
            lang: self.lang,
            size_bytes: self.size_bytes,
            line_count: self.line_count,
            symbol_count: self.symbols.len(),
            precision: self.precision,
        }
    }

    pub fn line_text(&self, line_1based: usize) -> &str {
        if line_1based == 0 {
            return "";
        }
        self.lines
            .get(line_1based - 1)
            .map(String::as_str)
            .unwrap_or("")
    }
}

#[derive(Debug, Clone, Default)]
pub struct CodeIndex {
    files: BTreeMap<String, ParsedFile>,
    defs_by_name: HashMap<String, Vec<(String, usize)>>,
    tokens_by_name: HashMap<String, Vec<(String, usize)>>,
    pub built_at: String,
    pub cache_reused_files: usize,
    pub version: String,
}

impl CodeIndex {
    pub fn new(version: impl Into<String>, built_at: impl Into<String>) -> Self {
        Self {
            files: BTreeMap::new(),
            defs_by_name: HashMap::new(),
            tokens_by_name: HashMap::new(),
            built_at: built_at.into(),
            cache_reused_files: 0,
            version: version.into(),
        }
    }

    pub fn from_files(
        files: Vec<ParsedFile>,
        version: impl Into<String>,
        built_at: impl Into<String>,
        cache_reused_files: usize,
    ) -> Self {
        let mut map = BTreeMap::new();
        for f in files {
            map.insert(f.path.clone(), f);
        }
        let mut idx = Self {
            files: map,
            defs_by_name: HashMap::new(),
            tokens_by_name: HashMap::new(),
            built_at: built_at.into(),
            cache_reused_files,
            version: version.into(),
        };
        idx.rebuild_lookup_tables();
        idx
    }

    pub fn upsert_file(&mut self, file: ParsedFile) {
        self.files.insert(file.path.clone(), file);
        self.rebuild_lookup_tables();
    }

    pub fn remove_file(&mut self, path: &str) -> bool {
        let existed = self.files.remove(path).is_some();
        if existed {
            self.rebuild_lookup_tables();
        }
        existed
    }

    pub fn files_map(&self) -> &BTreeMap<String, ParsedFile> {
        &self.files
    }

    pub fn get_file(&self, path: &str) -> Option<&ParsedFile> {
        self.files.get(path)
    }

    pub fn defs_for_name(&self, name: &str) -> Option<&[(String, usize)]> {
        self.defs_by_name.get(name).map(Vec::as_slice)
    }

    pub fn tokens_for_name(&self, name: &str) -> Option<&[(String, usize)]> {
        self.tokens_by_name.get(name).map(Vec::as_slice)
    }

    pub fn total_symbols(&self) -> usize {
        self.files.values().map(|f| f.symbols.len()).sum()
    }

    pub fn parse_errors_count(&self) -> usize {
        self.files.values().filter(|f| f.had_parse_error).count()
    }

    pub fn status(&self, stale_files: usize) -> IndexStatus {
        IndexStatus {
            files: self.files.len(),
            symbols: self.total_symbols(),
            built_at: self.built_at.clone(),
            stale_files,
            parse_errors: self.parse_errors_count(),
            cache_reused_files: self.cache_reused_files,
            version: self.version.clone(),
        }
    }

    fn rebuild_lookup_tables(&mut self) {
        self.defs_by_name.clear();
        self.tokens_by_name.clear();
        for (path, file) in &self.files {
            for (s_idx, sym) in file.symbols.iter().enumerate() {
                self.defs_by_name
                    .entry(sym.name.clone())
                    .or_default()
                    .push((path.clone(), s_idx));
            }
            for (t_idx, tok) in file.tokens.iter().enumerate() {
                self.tokens_by_name
                    .entry(tok.name.clone())
                    .or_default()
                    .push((path.clone(), t_idx));
            }
        }
    }
}
