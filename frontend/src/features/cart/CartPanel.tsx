import { useCallback, useEffect, useState } from "react";
import {
  cancelOrder,
  getCart,
  listOrders,
  setCartItem,
  streamOrderStatus,
} from "../../lib/api";
import type { Cart, Order } from "../../lib/types";

interface CartPanelProps {
  token: string;
  refreshTick: number;
}

const CHECK_LABELS: Record<string, string> = {
  DIET_OK: "Diet safe",
  ALLERGEN_FREE: "Allergen free",
  RESTAURANT_OPEN: "Restaurant open",
  WITHIN_BUDGET: "Within budget",
};

const ORDER_STAGES = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

export function CartPanel({ token, refreshTick }: CartPanelProps) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [busyDish, setBusyDish] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [c, o] = await Promise.all([getCart(token), listOrders(token)]);
      setCart(c);
      setOrders(o);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load cart");
    }
  }, [token]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshTick]);

  // Stream live status for the newest active order over SSE (G3)
  const activeOrder = orders.find(
    (o) => o.status !== "DELIVERED" && o.status !== "CANCELLED"
  );
  const activeOrderId = activeOrder?.id ?? null;

  useEffect(() => {
    if (!activeOrderId) return;
    const controller = new AbortController();
    void streamOrderStatus(
      token,
      activeOrderId,
      (updated) => {
        setOrders((prev) =>
          prev.map((o) => (o.id === updated.id ? updated : o))
        );
      },
      controller.signal
    ).catch(() => {
      // Ignore abort on unmount/order change
    });
    return () => {
      controller.abort();
    };
  }, [token, activeOrderId]);

  const handleQtyChange = async (dishId: string, newQty: number) => {
    setBusyDish(dishId);
    setError(null);
    try {
      const updated = await setCartItem(token, dishId, Math.max(0, newQty));
      setCart(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update cart");
    } finally {
      setBusyDish(null);
    }
  };

  const handleCancel = async (orderId: string) => {
    setError(null);
    try {
      const updated = await cancelOrder(token, orderId);
      setOrders((prev) =>
        prev.map((o) => (o.id === updated.id ? updated : o))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    }
  };

  return (
    <aside className="flex flex-col gap-4">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Live Cart</h2>
          {cart?.eta_minutes && (
            <span className="text-xs text-emerald-400">
              ETA ~{cart.eta_minutes} min
            </span>
          )}
        </div>

        {error && (
          <p className="mt-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-xs text-rose-300">
            {error}
          </p>
        )}

        {!cart || cart.items.length === 0 ? (
          <p className="mt-3 text-xs text-slate-400">
            Your cart is empty. Ask Genie to add something!
          </p>
        ) : (
          <>
            <p className="mt-1 text-xs text-slate-400">
              From <span className="text-slate-200">{cart.restaurant_name}</span>
            </p>
            <ul className="mt-3 divide-y divide-slate-800">
              {cart.items.map((item) => (
                <li
                  key={item.dish_id}
                  className="py-2.5 flex items-center justify-between gap-2 text-xs"
                >
                  <div>
                    <p className="font-medium text-slate-100">{item.name}</p>
                    <p className="text-slate-400">
                      ₹{item.unit_price} × {item.quantity} = ₹{item.line_total}
                    </p>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={busyDish === item.dish_id}
                      onClick={() =>
                        void handleQtyChange(item.dish_id, item.quantity - 1)
                      }
                      className="h-6 w-6 rounded border border-slate-700 text-slate-300 hover:border-slate-500"
                    >
                      −
                    </button>
                    <span className="w-5 text-center text-slate-200">
                      {item.quantity}
                    </span>
                    <button
                      type="button"
                      disabled={busyDish === item.dish_id}
                      onClick={() =>
                        void handleQtyChange(item.dish_id, item.quantity + 1)
                      }
                      className="h-6 w-6 rounded border border-slate-700 text-slate-300 hover:border-slate-500"
                    >
                      +
                    </button>
                  </div>
                </li>
              ))}
            </ul>

            <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-3 text-sm font-semibold text-white">
              <span>Total</span>
              <span>₹{cart.total}</span>
            </div>

            <div className="mt-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Safety Receipt
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {cart.policy_report.checks_passed.map((code) => (
                  <span
                    key={code}
                    className="rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300"
                  >
                    ✓ {CHECK_LABELS[code] ?? code}
                  </span>
                ))}
                {cart.policy_report.warnings.map((w) => (
                  <span
                    key={w}
                    className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-200"
                  >
                    ⚠ {w === "HIGH_VALUE_OVER_2000" ? "> ₹2,000 extra check" : w}
                  </span>
                ))}
              </div>
            </div>
          </>
        )}
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <h2 className="text-sm font-semibold text-white">Live Orders</h2>
        {orders.length === 0 ? (
          <p className="mt-2 text-xs text-slate-400">No orders placed yet.</p>
        ) : (
          <div className="mt-3 space-y-3">
            {orders.slice(0, 3).map((order) => {
              const stageIdx = ORDER_STAGES.indexOf(order.status);
              const cancellable =
                order.status === "PLACED" || order.status === "ACCEPTED";
              return (
                <div
                  key={order.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-slate-400">
                      #{order.id.slice(0, 8)}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 font-semibold ${
                        order.status === "CANCELLED"
                          ? "bg-rose-500/20 text-rose-300"
                          : order.status === "DELIVERED"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : "bg-sky-500/20 text-sky-300"
                      }`}
                    >
                      {order.status}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-200 font-medium">
                    ₹{order.total} · {order.items.length} item(s) · ETA{" "}
                    {order.eta_minutes}m
                  </p>
                  {order.status !== "CANCELLED" && (
                    <div className="mt-2 grid grid-cols-5 gap-1">
                      {ORDER_STAGES.map((stage, i) => (
                        <div
                          key={stage}
                          title={stage}
                          className={`h-1.5 rounded-full ${
                            i <= stageIdx ? "bg-emerald-400" : "bg-slate-800"
                          }`}
                        />
                      ))}
                    </div>
                  )}
                  {cancellable && (
                    <button
                      type="button"
                      onClick={() => void handleCancel(order.id)}
                      className="mt-2.5 rounded-lg border border-rose-500/40 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-500/10"
                    >
                      Cancel order
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
