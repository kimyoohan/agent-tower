pub struct Engine {
    pub capacity: usize,
}

impl Engine {
    pub fn execute(&self, factor: i32) -> i32 {
        compute(factor) + (self.capacity as i32)
    }
}

/// compute(999) inside doc comment must not be counted as reference
pub fn compute(x: i32) -> i32 {
    // compute(0) in line comment must be ignored
    /* Engine::execute in block comment must be ignored */
    let _note = "compute(42) inside string literal must be ignored";
    x * 2
}

pub fn unused_public_helper() -> i32 {
    compute(21)
}
