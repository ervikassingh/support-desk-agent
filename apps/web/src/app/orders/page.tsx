import { OrdersPanel } from '../../components/OrdersPanel';

export default function OrdersPage() {
  return (
    <>
      <header className="page-intro">
        <h1>Orders</h1>
        <p>
          Add an order the chat can look up. Pick a test case, change the fields that affect the
          answer, then save. Delete removes the order and any refund on it.
        </p>
      </header>
      <OrdersPanel />
    </>
  );
}
