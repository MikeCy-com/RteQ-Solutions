// Run only in an authorized admin mongosh session. No application credentials.
const admin = db.getSiblingDB("admin");
const username = "rteq_backup";
if (admin.getUser(username)) {
  throw new Error("Backup account already exists. Review roles and rotate explicitly; do not overwrite.");
}
admin.createUser({
  user: username,
  pwd: passwordPrompt(),
  roles: [{role: "backup", db: "admin"}]
});
print("Dedicated MongoDB backup account created.");
