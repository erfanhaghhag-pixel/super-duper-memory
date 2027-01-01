package com.erfan.titan53;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final String BASE_URL = "http://127.0.0.1:8765";
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private EditText tokenInput;
    private LinearLayout content;
    private TextView statusText;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(18), dp(18), dp(24));
        scroll.addView(root);

        TextView heading = new TextView(this);
        heading.setText("TITAN 53\nSOVEREIGN OWNER CONSOLE");
        heading.setTextSize(23);
        heading.setGravity(Gravity.CENTER);
        heading.setPadding(0, 0, 0, dp(12));
        root.addView(heading);

        TextView owner = new TextView(this);
        owner.setText("مالک پروژه: Erfan Haghi\nفعلاً احراز دسترسی با کلید محرمانهٔ محلی انجام می‌شود؛ این نسخه هنوز هویت شخص را با اثر انگشت یا چهره تشخیص نمی‌دهد.");
        owner.setTextSize(15);
        root.addView(owner);

        tokenInput = new EditText(this);
        tokenInput.setSingleLine(true);
        tokenInput.setHint("توکن مالک از فایل .owner_token در Termux");
        tokenInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        root.addView(tokenInput, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(54)));

        TextView privacy = new TextView(this);
        privacy.setText("کلید در برنامه ذخیره نمی‌شود. ارتباط فقط با 127.0.0.1 انجام می‌شود. مجوز مکان، مخاطبین، پیام‌ها، دوربین، میکروفون یا فایل‌های شخصی درخواست نمی‌شود.");
        privacy.setTextSize(12);
        privacy.setPadding(0, dp(4), 0, dp(12));
        root.addView(privacy);

        statusText = new TextView(this);
        statusText.setText("وضعیت: منتظر اتصال به هستهٔ محلی Termux");
        statusText.setTextSize(14);
        statusText.setPadding(0, dp(8), 0, dp(8));
        root.addView(statusText);

        addButton(root, "بررسی سلامت هسته", v -> call("GET", "/health", null, false));
        addButton(root, "وضعیت صف و رویدادها", v -> call("GET", "/status", null, false));
        addButton(root, "ایجاد وظیفهٔ کامپایل", v -> createTask("compile"));
        addButton(root, "ایجاد وظیفهٔ آزمون کامل", v -> createTask("unit_tests"));
        addButton(root, "بارگذاری فهرست وظایف", v -> call("GET", "/tasks", null, true));
        addButton(root, "نمایش گزارش ممیزی", v -> call("GET", "/events", null, true));

        TextView listHeading = new TextView(this);
        listHeading.setText("\nوظایف و خروجی:");
        listHeading.setTextSize(18);
        root.addView(listHeading);
        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        root.addView(content);
        setContentView(scroll);
    }

    private void addButton(LinearLayout parent, String label, View.OnClickListener action) {
        Button button = new Button(this);
        button.setText(label);
        button.setOnClickListener(action);
        parent.addView(button, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(50)));
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private String ownerToken() {
        return tokenInput.getText().toString().trim();
    }

    private void createTask(String action) {
        String token = ownerToken();
        if (token.isEmpty()) { showStatus("ابتدا توکن مالک را از Termux وارد کن."); return; }
        try {
            JSONObject body = new JSONObject();
            body.put("title", action.equals("compile") ? "بررسی کامپایل TITAN 53" : "اجرای آزمون‌های TITAN 53");
            body.put("description", "درخواست از کنسول اندرویدی مالک");
            body.put("action", action);
            callWithToken("POST", "/tasks", body, token);
        } catch (Exception ex) { showStatus("ساخت درخواست ناموفق بود: " + ex.getMessage()); }
    }

    private void call(String method, String path, JSONObject body, boolean authenticated) {
        String token = authenticated ? ownerToken() : "";
        if (authenticated && token.isEmpty()) { showStatus("برای این بخش توکن مالک لازم است."); return; }
        callWithToken(method, path, body, token);
    }

    private void callWithToken(String method, String path, JSONObject body, String token) {
        showStatus("در حال ارتباط با هستهٔ محلی...");
        io.execute(() -> {
            HttpURLConnection connection = null;
            try {
                URL url = new URL(BASE_URL + path);
                connection = (HttpURLConnection) url.openConnection();
                connection.setRequestMethod(method);
                connection.setConnectTimeout(3500);
                connection.setReadTimeout(10000);
                connection.setUseCaches(false);
                connection.setInstanceFollowRedirects(false);
                connection.setRequestProperty("Accept", "application/json");
                if (!token.isEmpty()) connection.setRequestProperty("Authorization", "Bearer " + token);
                if (body != null) {
                    connection.setDoOutput(true);
                    connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                    byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                    try (OutputStream out = connection.getOutputStream()) { out.write(bytes); }
                }
                int code = connection.getResponseCode();
                InputStream stream = code >= 400 ? connection.getErrorStream() : connection.getInputStream();
                String response = readStream(stream);
                final int resultCode = code;
                final String resultBody = response;
                runOnUiThread(() -> renderResponse(path, resultCode, resultBody));
            } catch (Exception ex) {
                String message = ex.getClass().getSimpleName() + ": " + ex.getMessage();
                runOnUiThread(() -> showStatus("اتصال برقرار نشد؛ سرویس Termux را بررسی کن. " + message));
            } finally { if (connection != null) connection.disconnect(); }
        });
    }

    private String readStream(InputStream stream) throws Exception {
        if (stream == null) return "";
        StringBuilder text = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                text.append(line).append('\n');
                if (text.length() > 20000) break;
            }
        }
        return text.toString();
    }

    private void renderResponse(String path, int code, String raw) {
        showStatus("پاسخ هسته: HTTP " + code);
        content.removeAllViews();
        try {
            JSONObject json = new JSONObject(raw);
            if (path.equals("/tasks") && json.has("tasks")) {
                JSONArray tasks = json.getJSONArray("tasks");
                for (int i = 0; i < tasks.length(); i++) renderTask(tasks.getJSONObject(i));
            } else {
                TextView output = new TextView(this);
                output.setText(json.toString(2));
                output.setTextIsSelectable(true);
                content.addView(output);
                if (json.has("task")) renderTask(json.getJSONObject("task"));
            }
        } catch (Exception ex) {
            TextView output = new TextView(this);
            output.setText(raw.isEmpty() ? "پاسخ خالی" : raw);
            output.setTextIsSelectable(true);
            content.addView(output);
        }
    }

    private void renderTask(JSONObject task) throws Exception {
        String id = task.optString("id", "");
        String state = task.optString("state", "unknown");
        TextView summary = new TextView(this);
        summary.setPadding(0, dp(10), 0, dp(4));
        summary.setTextSize(14);
        summary.setText(task.optString("title", "وظیفه") + "\nشناسه: " + id +
            "\nعملیات: " + task.optString("action") + "\nوضعیت: " + state +
            (task.has("exit_code") ? "\nکد خروج: " + task.optInt("exit_code") : "") +
            (task.has("output") ? "\nخروجی:\n" + task.optString("output") : ""));
        summary.setTextIsSelectable(true);
        content.addView(summary);
        if ("awaiting_approval".equals(state) && id.length() == 32) {
            addButton(content, "تأیید و اجرای این وظیفه", v -> approveTask(id));
            addButton(content, "رد این وظیفه", v -> rejectTask(id));
        }
    }

    private void approveTask(String id) {
        String token = ownerToken();
        if (token.isEmpty()) { showStatus("توکن مالک وارد نشده است."); return; }
        callWithToken("POST", "/tasks/" + id + "/approve", null, token);
    }

    private void rejectTask(String id) {
        EditText reason = new EditText(this);
        reason.setText("نیازمند بازبینی");
        new AlertDialog.Builder(this).setTitle("رد وظیفه")
            .setMessage("علت رد را وارد کن.").setView(reason)
            .setNegativeButton("بازگشت", null)
            .setPositiveButton("ثبت رد", (dialog, which) -> {
                try {
                    JSONObject body = new JSONObject();
                    body.put("reason", reason.getText().toString());
                    callWithToken("POST", "/tasks/" + id + "/reject", body, ownerToken());
                } catch (Exception ex) { showStatus("ثبت رد ناموفق بود: " + ex.getMessage()); }
            }).show();
    }

    private void showStatus(String message) {
        runOnUiThread(() -> statusText.setText(message));
    }

    @Override protected void onDestroy() {
        super.onDestroy();
        io.shutdownNow();
    }
}
