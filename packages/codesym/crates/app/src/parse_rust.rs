use crate::parse_polyglot::parse_lexical_fallback;
use crate::parse_rust_tokens::extract_rust_tokens;
use codesym_core::{Language, ParsedFile, Precision, SymbolId, SymbolKind, SymbolRecord};
use proc_macro2::Span;
use std::collections::BTreeSet;
use syn::spanned::Spanned;
use syn::{Fields, ImplItem, Item, TraitItem, Type, UseTree};

struct RustAstCtx<'a> {
    vpath: &'a str,
    lines: &'a [String],
    symbols: Vec<SymbolRecord>,
    imports: BTreeSet<String>,
    def_positions: BTreeSet<(String, usize, usize)>,
}

impl<'a> RustAstCtx<'a> {
    fn push(
        &mut self,
        raw_name: &str,
        kind: SymbolKind,
        ident_span: Span,
        full_span: Span,
        container: Option<&str>,
    ) {
        let clean_name = raw_name.strip_prefix("r#").unwrap_or(raw_name).to_string();
        let line = ident_span.start().line.max(1);
        let col = ident_span.start().column + 1;
        let end_line = full_span.end().line.max(line);
        let signature = self
            .lines
            .get(line - 1)
            .map(|s| s.trim().to_string())
            .unwrap_or_else(|| clean_name.clone());

        self.def_positions.insert((clean_name.clone(), line, col));
        self.symbols.push(SymbolRecord {
            id: SymbolId::build(Language::Rust, self.vpath, line, &clean_name),
            name: clean_name,
            kind,
            lang: Language::Rust,
            path: self.vpath.to_string(),
            line,
            col,
            end_line,
            container: container.map(ToString::to_string),
            signature,
            precision: Precision::Ast,
        });
    }
}

pub fn parse_rust_file(
    vpath: &str,
    clean_text: &str,
    lines: Vec<String>,
    size_bytes: u64,
    mtime_secs: u64,
    content_hash: String,
) -> ParsedFile {
    let Ok(ast) = syn::parse_file(clean_text) else {
        return parse_lexical_fallback(
            vpath,
            Language::Rust,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
            true,
        );
    };

    let mut ctx = RustAstCtx {
        vpath,
        lines: &lines,
        symbols: Vec::new(),
        imports: BTreeSet::new(),
        def_positions: BTreeSet::new(),
    };
    collect_items(&ast.items, None, &mut ctx);
    let tokens = extract_rust_tokens(clean_text, &ctx.def_positions);

    ParsedFile {
        path: vpath.to_string(),
        lang: Language::Rust,
        size_bytes,
        mtime_secs,
        content_hash,
        line_count: lines.len(),
        precision: Precision::Ast,
        had_parse_error: false,
        imports: ctx.imports,
        symbols: ctx.symbols,
        tokens,
        lines,
    }
}

fn collect_items(items: &[Item], container: Option<&str>, ctx: &mut RustAstCtx<'_>) {
    for item in items {
        collect_single_item(item, container, ctx);
    }
}

fn collect_single_item(item: &Item, container: Option<&str>, ctx: &mut RustAstCtx<'_>) {
    match item {
        Item::Fn(f) => ctx.push(
            &f.sig.ident.to_string(),
            SymbolKind::Function,
            f.sig.ident.span(),
            f.span(),
            container,
        ),
        Item::Struct(s) => {
            let sname = s.ident.to_string();
            ctx.push(
                &sname,
                SymbolKind::Struct,
                s.ident.span(),
                s.span(),
                container,
            );
            collect_struct_fields(&s.fields, &sname, ctx);
        }
        Item::Enum(e) => {
            ctx.push(
                &e.ident.to_string(),
                SymbolKind::Enum,
                e.ident.span(),
                e.span(),
                container,
            );
        }
        Item::Trait(t) => {
            let tname = t.ident.to_string();
            ctx.push(
                &tname,
                SymbolKind::Trait,
                t.ident.span(),
                t.span(),
                container,
            );
            collect_trait_items(&t.items, &tname, ctx);
        }
        Item::Impl(imp) => {
            let target = extract_type_name(&imp.self_ty);
            collect_impl_items(&imp.items, &target, ctx);
        }
        Item::Type(ty) => {
            ctx.push(
                &ty.ident.to_string(),
                SymbolKind::Type,
                ty.ident.span(),
                ty.span(),
                container,
            );
        }
        Item::Const(c) => {
            ctx.push(
                &c.ident.to_string(),
                SymbolKind::Const,
                c.ident.span(),
                c.span(),
                container,
            );
        }
        Item::Static(st) => {
            ctx.push(
                &st.ident.to_string(),
                SymbolKind::Var,
                st.ident.span(),
                st.span(),
                container,
            );
        }
        Item::Mod(m) => {
            let mname = m.ident.to_string();
            ctx.push(
                &mname,
                SymbolKind::Module,
                m.ident.span(),
                m.span(),
                container,
            );
            if let Some((_, sub_items)) = &m.content {
                collect_items(sub_items, Some(&mname), ctx);
            }
        }
        Item::Macro(mac) => {
            if let Some(ident) = &mac.ident {
                ctx.push(
                    &ident.to_string(),
                    SymbolKind::Macro,
                    ident.span(),
                    mac.span(),
                    container,
                );
            }
        }
        Item::Use(u) => collect_use_tree(&u.tree, &mut ctx.imports),
        _ => {}
    }
}

fn collect_struct_fields(fields: &Fields, struct_name: &str, ctx: &mut RustAstCtx<'_>) {
    if let Fields::Named(named) = fields {
        for field in &named.named {
            if let Some(ident) = &field.ident {
                ctx.push(
                    &ident.to_string(),
                    SymbolKind::Field,
                    ident.span(),
                    field.span(),
                    Some(struct_name),
                );
            }
        }
    }
}

fn collect_trait_items(items: &[TraitItem], trait_name: &str, ctx: &mut RustAstCtx<'_>) {
    for ti in items {
        match ti {
            TraitItem::Fn(f) => ctx.push(
                &f.sig.ident.to_string(),
                SymbolKind::Method,
                f.sig.ident.span(),
                f.span(),
                Some(trait_name),
            ),
            TraitItem::Const(c) => ctx.push(
                &c.ident.to_string(),
                SymbolKind::Const,
                c.ident.span(),
                c.span(),
                Some(trait_name),
            ),
            TraitItem::Type(t) => ctx.push(
                &t.ident.to_string(),
                SymbolKind::Type,
                t.ident.span(),
                t.span(),
                Some(trait_name),
            ),
            _ => {}
        }
    }
}

fn collect_impl_items(items: &[ImplItem], target: &str, ctx: &mut RustAstCtx<'_>) {
    for ii in items {
        match ii {
            ImplItem::Fn(f) => ctx.push(
                &f.sig.ident.to_string(),
                SymbolKind::Method,
                f.sig.ident.span(),
                f.span(),
                Some(target),
            ),
            ImplItem::Const(c) => ctx.push(
                &c.ident.to_string(),
                SymbolKind::Const,
                c.ident.span(),
                c.span(),
                Some(target),
            ),
            ImplItem::Type(t) => ctx.push(
                &t.ident.to_string(),
                SymbolKind::Type,
                t.ident.span(),
                t.span(),
                Some(target),
            ),
            _ => {}
        }
    }
}

fn extract_type_name(ty: &Type) -> String {
    match ty {
        Type::Path(tp) => tp
            .path
            .segments
            .last()
            .map(|seg| seg.ident.to_string())
            .unwrap_or_else(|| "impl".to_string()),
        Type::Reference(r) => extract_type_name(&r.elem),
        _ => "impl".to_string(),
    }
}

fn collect_use_tree(tree: &UseTree, imports: &mut BTreeSet<String>) {
    match tree {
        UseTree::Path(p) => collect_use_tree(&p.tree, imports),
        UseTree::Name(n) => {
            let s = n.ident.to_string();
            if s != "self" {
                imports.insert(s);
            }
        }
        UseTree::Rename(r) => {
            imports.insert(r.rename.to_string());
        }
        UseTree::Group(g) => {
            for item in &g.items {
                collect_use_tree(item, imports);
            }
        }
        UseTree::Glob(_) => {}
    }
}
