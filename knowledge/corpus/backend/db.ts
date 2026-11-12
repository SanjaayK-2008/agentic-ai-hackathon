export interface UserRecord {
  id: string;
  email: string;
  passwordHash: string;
}

export interface PaymentRecord {
  id: string;
  userId: string;
  amount: number;
  currency: string;
  status: "pending" | "succeeded" | "failed";
}

export async function query<T = any>(sql: string, params: unknown[] = []): Promise<T[]> {
  // Database query execution with parameterized values
  return [];
}
