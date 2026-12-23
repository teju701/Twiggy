export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export interface Profile {
  user_id: string;
  email: string;
  name: string;
  address: string;
  city: string;
  lat: number;
  lng: number;
  diet: DietType;
  allergens: string[];
  default_budget: number;
  default_budget_paise: number;
}

export interface AuthResponse {
  token: string;
  profile: Profile;
}

export interface ToolTrace {
  tool: string;
  arguments: Record<string, unknown>;
  result: Record<string, unknown>;
  status?: "running" | "done" | "error";
}

export interface SessionConstraints {
  diet?: string | null;
  allergens?: string[];
  max_budget?: number | null;
  max_eta_min?: number | null;
  pending_high_value?: boolean;
  high_value_acked?: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTraces?: ToolTrace[];
}

export interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  unit_price_paise: number;
  line_total: number;
  line_total_paise: number;
}

export interface PolicyViolation {
  code: string;
  message: string;
  dish_id?: string | null;
}

export interface CartPolicyReport {
  allowed: boolean;
  total: number;
  total_paise: number;
  high_value: boolean;
  over_budget: boolean;
  checks_passed: string[];
  warnings: string[];
  violations: PolicyViolation[];
}

export interface Cart {
  restaurant_id: string | null;
  restaurant_name: string | null;
  version: number;
  items: CartItem[];
  total: number;
  total_paise: number;
  eta_minutes: number | null;
  policy_report: CartPolicyReport;
}

export interface OrderTimelineEvent {
  status: string;
  occurred_at: string;
}

export interface Order {
  id: string;
  restaurant_id: string;
  status: string;
  total: number;
  total_paise: number;
  eta_minutes: number;
  items: CartItem[];
  placed_at: string;
  cancelled_at: string | null;
  timeline: OrderTimelineEvent[];
}
