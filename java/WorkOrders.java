import java.nio.file.Paths;
import java.sql.*;
import java.util.UUID;
import java.util.TreeMap;
import java.util.Map;

/** Local command boundary. Only task and batch/record identifiers cross it. */
public class WorkOrders {
    public static void main(String[] args) throws Exception {
        String task = UUID.fromString(args[1]).toString();
        if (args.length < 3) throw new IllegalArgumentException("empty draft");
        try (Connection c = DriverManager.getConnection("jdbc:derby:" + Paths.get(args[0]).toAbsolutePath() + ";create=true")) {
            create(c, "CREATE TABLE orders (task_id VARCHAR(36) PRIMARY KEY, ticket VARCHAR(36) NOT NULL UNIQUE)");
            create(c, "CREATE TABLE order_rows (task_id VARCHAR(36) REFERENCES orders(task_id), batch_id VARCHAR(128), record_id VARCHAR(128), PRIMARY KEY(task_id,record_id))");
            c.setAutoCommit(false);
            try {
                String ticket = find(c, task);
                if (ticket == null) {
                    ticket = UUID.randomUUID().toString();
                    try (PreparedStatement p = c.prepareStatement("INSERT INTO orders VALUES (?,?)")) {
                        p.setString(1,task); p.setString(2,ticket); p.executeUpdate();
                    }
                    try (PreparedStatement p = c.prepareStatement("INSERT INTO order_rows VALUES (?,?,?)")) {
                        for (int i=2; i<args.length; i+=2) {
                            p.setString(1,task); p.setString(2,args[i]); p.setString(3,args[i+1]); p.addBatch();
                        }
                        p.executeBatch();
                    }
                }
                Map<String,String> expected = new TreeMap<>();
                for (int i=2; i<args.length; i+=2) expected.put(args[i+1],args[i]);
                try (PreparedStatement p = c.prepareStatement("SELECT record_id,batch_id FROM order_rows WHERE task_id=?")) {
                    p.setString(1,task);
                    try (ResultSet rs = p.executeQuery()) {
                        Map<String,String> stored = new TreeMap<>();
                        while (rs.next()) stored.put(rs.getString(1),rs.getString(2));
                        if (!stored.equals(expected)) throw new SQLException("Stored draft differs from request");
                        c.commit();
                        System.out.println(ticket + " " + stored.size());
                    }
                }
            } catch (Exception err) {
                c.rollback(); throw err;
            }
        }
    }
    static void create(Connection c, String sql) throws SQLException {
        try (Statement s = c.createStatement()) { s.executeUpdate(sql); }
        catch (SQLException e) { if (!"X0Y32".equals(e.getSQLState())) throw e; }
    }
    static String find(Connection c, String task) throws SQLException {
        try (PreparedStatement p = c.prepareStatement("SELECT ticket FROM orders WHERE task_id=?")) {
            p.setString(1,task);
            try (ResultSet r = p.executeQuery()) { return r.next() ? r.getString(1) : null; }
        }
    }
}

