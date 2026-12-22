(function () {
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  window.scrollTo(0, 0);

  var dateSelect = document.getElementById("dateSelect");
  var metaRow = document.getElementById("metaRow");
  var noteBox = document.getElementById("noteBox");
  var redditList = document.getElementById("redditList");
  var steamList = document.getElementById("steamList");
  var redditCount = document.getElementById("redditCount");
  var steamCount = document.getElementById("steamCount");
  var indexData = null;

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtTime(post) {
    var posted = post.posted_label || formatUtc(post.posted_utc) || "";
    var active = post.last_active_label || formatUtc(post.last_active_utc) || "";
    if (posted && active && active !== posted) {
      return "发帖 " + posted + " · 最近活跃 " + active;
    }
    return posted || active || "时间未知";
  }

  function formatUtc(value) {
    if (!value) return "";
    var d = new Date(value);
    if (isNaN(d.getTime())) return value;
    var pad = function (n) { return String(n).padStart(2, "0"); };
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()) +
      " " + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) + " UTC";
  }

  function copyText(text, btn) {
    var done = function () {
      var old = btn.textContent;
      btn.textContent = "已复制";
      setTimeout(function () { btn.textContent = old; }, 1400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () {
        fallbackCopy(text);
        done();
      });
    } else {
      fallbackCopy(text);
      done();
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(ta);
  }

  function renderPosts(posts, kind, emptyText) {
    if (!posts || !posts.length) {
      return '<div class="empty">' + esc(emptyText || "这一天没有匹配的帖子。") + "</div>";
    }
    return posts.map(function (post) {
      var kws = (post.keywords || []).map(function (k) {
        return '<span class="kw">' + esc(k) + "</span>";
      }).join("");
      var sourceClass = kind === "steam" ? "steam" : "reddit";
      var bits = [];
      if (post.author) bits.push(esc(post.author));
      bits.push(esc(fmtTime(post)));
      if (post.score != null) bits.push("赞 " + esc(post.score));
      if (post.num_comments != null) bits.push("评论 " + esc(post.num_comments));
      if (post.replies != null) bits.push("回复 " + esc(post.replies));
      if (post.data_origin === "extracted_from_old_report") bits.push("旧日报提取，字段可能不全");
      if (post.data_origin === "reddit_raw_snapshot") bits.push("历史标题快照");
      var snippet = post.snippet
        ? '<p class="snippet">' + esc(post.snippet) + "</p>"
        : "";
      var reply = post.suggested_reply || "";
      return (
        '<article class="card">' +
          '<div class="card-top">' +
            '<span class="badge ' + sourceClass + '">' + esc(post.source_label || "") + "</span>" +
            '<span class="badge kind">匹配原因：' + esc(post.demand_type || "需求") + "</span>" +
            kws +
          "</div>" +
          '<a class="title" href="' + esc(post.url || "#") + '" target="_blank" rel="noopener">' + esc(post.title || "") + "</a>" +
          '<div class="submeta">' + bits.join(" · ") + "</div>" +
          snippet +
          '<div class="reply">' +
            '<div class="reply-head"><span>建议回复</span>' +
            '<button class="copy-btn" type="button">复制回复</button></div>' +
            '<p class="reply-text"></p>' +
          "</div>" +
        "</article>"
      );
    }).join("");
  }

  function bindCopy(root) {
    root.querySelectorAll(".card").forEach(function (card) {
      var btn = card.querySelector(".copy-btn");
      var textEl = card.querySelector(".reply-text");
      if (!btn || !textEl) return;
      btn.addEventListener("click", function () {
        copyText(textEl.textContent, btn);
      });
    });
  }

  function fillReplyText(root, posts) {
    var cards = root.querySelectorAll(".card");
    posts.forEach(function (post, i) {
      if (cards[i]) {
        cards[i].querySelector(".reply-text").textContent = post.suggested_reply || "";
      }
    });
  }

  function renderDay(day) {
    var redditPosts = (day.reddit && day.reddit.posts) || [];
    var steamPosts = (day.steam && day.steam.posts) || [];
    var fallback = day.reddit && day.reddit.fallback;

    redditCount.textContent = redditPosts.length + " 帖";
    steamCount.textContent = steamPosts.length + " 帖";

    var html = renderPosts(
      redditPosts,
      "reddit",
      fallback ? "当日实时 Reddit 无命中。" : "这一天没有匹配的帖子。"
    );
    if ((!redditPosts.length) && fallback) {
      html +=
        '<div class="fallback"><h3>最近可用历史快照 · ' + esc(fallback.date || "") + "</h3>" +
        '<p class="lead">' + esc(fallback.note || "") + "</p>" +
        renderPosts(fallback.posts || [], "reddit") +
        "</div>";
    }
    redditList.innerHTML = html;
    steamList.innerHTML = renderPosts(steamPosts, "steam");
    fillReplyText(redditList, redditPosts.concat((fallback && fallback.posts) || []));
    fillReplyText(steamList, steamPosts);
    bindCopy(redditList);
    bindCopy(steamList);

    var chips = [
      "<span class='chip'>日期 <strong>" + esc(day.date) + "</strong></span>",
      "<span class='chip'>Reddit <strong>" + redditPosts.length + "</strong></span>",
      "<span class='chip'>Steam <strong>" + steamPosts.length + "</strong></span>"
    ];
    var src = day.sources || {};
    if (src.steam && src.steam.status) {
      chips.push("<span class='chip'>Steam 来源 <strong>" + esc(src.steam.status) + "</strong></span>");
    }
    metaRow.innerHTML = chips.join("");

    var notes = (day.notes || []).slice();
    if (src.steam && src.steam.note) notes.push(src.steam.note);
    if (src.reddit && src.reddit.DeadlockTheGame && src.reddit.DeadlockTheGame.note) {
      notes.push("r/DeadlockTheGame：" + src.reddit.DeadlockTheGame.note);
    }
    if (src.reddit && src.reddit.DeadlockGame && src.reddit.DeadlockGame.note) {
      notes.push("r/DeadlockGame：" + src.reddit.DeadlockGame.note);
    }
    if (src.reddit && src.reddit.okbuddylash && src.reddit.okbuddylash.note) {
      notes.push("r/okbuddylash：" + src.reddit.okbuddylash.note);
    }
    if (notes.length) {
      noteBox.hidden = false;
      noteBox.innerHTML = notes.map(function (n) { return "<p>" + esc(n) + "</p>"; }).join("");
    } else {
      noteBox.hidden = true;
      noteBox.innerHTML = "";
    }
    window.scrollTo(0, 0);
  }

  function loadDay(date) {
    redditList.innerHTML = '<div class="empty">正在读取…</div>';
    steamList.innerHTML = '<div class="empty">正在读取…</div>';
    fetch("../data/" + date + ".json", { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("missing");
        return r.json();
      })
      .then(renderDay)
      .catch(function () {
        redditList.innerHTML = '<div class="empty">这一天的数据文件不存在。</div>';
        steamList.innerHTML = '<div class="empty">这一天的数据文件不存在。</div>';
      });
  }

  function setDate(date) {
    dateSelect.value = date;
    var url = new URL(window.location.href);
    url.searchParams.set("date", date);
    history.replaceState(null, "", url);
    loadDay(date);
  }

  document.getElementById("prevDay").addEventListener("click", function () {
    var i = indexData.dates.indexOf(dateSelect.value);
    if (i < indexData.dates.length - 1) setDate(indexData.dates[i + 1]);
  });
  document.getElementById("nextDay").addEventListener("click", function () {
    var i = indexData.dates.indexOf(dateSelect.value);
    if (i > 0) setDate(indexData.dates[i - 1]);
  });
  dateSelect.addEventListener("change", function () {
    setDate(dateSelect.value);
  });

  fetch("../data/index.json", { cache: "no-store" })
    .then(function (r) { return r.json(); })
    .then(function (idx) {
      indexData = idx;
      dateSelect.innerHTML = idx.dates.map(function (d) {
        var tag = d === idx.latest ? " · 最新" : "";
        return '<option value="' + esc(d) + '">' + esc(d) + tag + "</option>";
      }).join("");
      var wanted = new URL(window.location.href).searchParams.get("date");
      var start = idx.dates.indexOf(wanted) >= 0 ? wanted : idx.latest;
      setDate(start);
    })
    .catch(function () {
      noteBox.hidden = false;
      noteBox.innerHTML = "<p>无法读取 data/index.json。</p>";
    });

  window.addEventListener("pageshow", function () { window.scrollTo(0, 0); });
})();
