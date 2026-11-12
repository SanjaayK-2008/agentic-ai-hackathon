import { query, UserRecord } from "./db";
import { UnauthorizedError } from "./errors";

export class AuthService {
  async login(email: string, pass: string): Promise<{ token: string; user: UserRecord }> {
    const users = await query<UserRecord>("SELECT * FROM users WHERE email = $1", [email]);
    if (!users.length || users[0].passwordHash !== pass) {
      throw new UnauthorizedError("Invalid credentials");
    }
    return { token: `token_${users[0].id}`, user: users[0] };
  }

  async register(email: string, pass: string): Promise<UserRecord> {
    const created = await query<UserRecord>(
      "INSERT INTO users (email, password_hash) VALUES ($1, $2) RETURNING *",
      [email, pass]
    );
    return created[0];
  }
}

export const authService = new AuthService();
