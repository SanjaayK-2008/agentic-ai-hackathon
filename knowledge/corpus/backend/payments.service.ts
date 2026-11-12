import { query, PaymentRecord } from "./db";
import { NotFoundError, PaymentError } from "./errors";

export class PaymentsService {
  async charge(userId: string, amount: number, currency: string): Promise<PaymentRecord> {
    if (amount <= 0) throw new PaymentError("Charge amount must be positive");
    const rows = await query<PaymentRecord>(
      "INSERT INTO payments (user_id, amount, currency, status) VALUES ($1, $2, $3, $4) RETURNING *",
      [userId, amount, currency, "succeeded"]
    );
    return rows[0];
  }

  async getPayment(id: string): Promise<PaymentRecord> {
    const rows = await query<PaymentRecord>("SELECT * FROM payments WHERE id = $1", [id]);
    if (!rows.length) throw new NotFoundError(`Payment ${id} not found`);
    return rows[0];
  }
}

export const paymentsService = new PaymentsService();
