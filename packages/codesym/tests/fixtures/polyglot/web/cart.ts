export interface PriceRule {
    rate: number;
}

export class CartService {
    checkout(amount: number): string {
        // formatPrice(0) in comment must be ignored
        const tpl = `formatPrice(999) in template literal`;
        void tpl;
        return formatPrice(amount);
    }
}

export function formatPrice(v: number): string {
    return String(v);
}

export const normalizeAmount = (n: number): number => {
    return n > 0 ? n : 0;
};
