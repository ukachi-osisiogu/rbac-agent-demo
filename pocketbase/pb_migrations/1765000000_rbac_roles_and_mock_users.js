/// <reference path="../pb_data/types.d.ts" />

// Adds role and tenant to the built-in "users" auth collection, locks the collection down
// so users cannot sign up or change their own role, and seeds three mock users.
// Runs automatically on first start (PocketBase applies pb_migrations on boot).

const MOCK_USERS = [
  { email: "user1@acme.test",   name: "Mock User 1", role: "pii_reader",    tenant: "acme",   pwEnv: "MOCK_USER_1_PASSWORD", pwDefault: "mock-user-1-pass" },
  { email: "user2@acme.test",   name: "Mock User 2", role: "support_basic", tenant: "acme",   pwEnv: "MOCK_USER_2_PASSWORD", pwDefault: "mock-user-2-pass" },
  { email: "user3@globex.test", name: "Mock User 3", role: "pii_reader",    tenant: "globex", pwEnv: "MOCK_USER_3_PASSWORD", pwDefault: "mock-user-3-pass" },
];

migrate((app) => {
  const users = app.findCollectionByNameOrId("users");

  users.fields.add(new SelectField({
    name: "role",
    required: true,
    maxSelect: 1,
    values: ["pii_reader", "support_basic"],
  }));
  users.fields.add(new TextField({
    name: "tenant",
    required: true,
    max: 64,
  }));

  // Security: no public sign-up, and no self-service edits. Otherwise any user could
  // PATCH their own record and promote themselves to pii_reader or switch tenant.
  // Only superusers (the admin UI) can create, edit or delete users.
  users.createRule = null;
  users.updateRule = null;
  users.deleteRule = null;
  // Users may still read their own record, which auth-refresh relies on.
  users.listRule = "id = @request.auth.id";
  users.viewRule = "id = @request.auth.id";

  app.save(users);

  for (const u of MOCK_USERS) {
    const record = new Record(users);
    record.set("email", u.email);
    record.set("name", u.name);
    record.set("role", u.role);
    record.set("tenant", u.tenant);
    record.set("verified", true);
    record.setPassword($os.getenv(u.pwEnv) || u.pwDefault);
    app.save(record);
  }
}, (app) => {
  for (const u of MOCK_USERS) {
    try {
      app.delete(app.findAuthRecordByEmail("users", u.email));
    } catch (_) { /* already gone */ }
  }
  const users = app.findCollectionByNameOrId("users");
  users.fields.removeByName("role");
  users.fields.removeByName("tenant");
  app.save(users);
});
