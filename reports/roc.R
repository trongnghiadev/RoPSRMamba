# Hàm cho phần A6: AUC, bootstrap theo cụm, DeLong cho dữ liệu theo cụm, McNemar chính xác.

auc <- function(y, s) {
  n1 <- as.numeric(sum(y)); n0 <- length(y) - n1
  if (n1 == 0 || n0 == 0) return(NA_real_)
  (sum(rank(s)[y == 1]) - n1 * (n1 + 1) / 2) / (n1 * n0)
}

# n lần lấy mẫu lại cả cụm (bệnh nhân, nhóm chia tập), trả về chỉ số hàng
draws <- function(cluster, n = 2000) {
  rows <- split(seq_along(cluster), cluster)
  lapply(seq_len(n), \(i) unlist(rows[sample.int(length(rows), replace = TRUE)], use.names = FALSE))
}

# AUC trên từng lần lấy mẫu. Mã hóa hạng một lần rồi đếm, không phải sắp xếp lại mỗi lần
boot_auc <- function(y, s, rows) {
  level <- match(s, sort(unique(s))); k <- max(level); pos <- y == 1
  vapply(rows, \(i) {
    p <- tabulate(level[i][pos[i]], k); n <- tabulate(level[i][!pos[i]], k)
    sum(p * (cumsum(n) - n / 2)) / (as.numeric(sum(p)) * sum(n))
  }, 0)
}

ci95 <- function(x) unname(quantile(x, c(0.025, 0.975), na.rm = TRUE))

# AUC của từng cột điểm và ma trận hiệp phương sai của chúng. Obuchowski (1997), doi:10.2307/2533958;
# khi mỗi cụm chỉ có một hàng thì trùng DeLong và cs. (1988), doi:10.2307/2531595.
clustered_delong <- function(y, scores, cluster) {
  scores <- as.matrix(scores); pos <- y == 1
  m <- sum(pos); n <- sum(!pos); a <- apply(scores, 2, \(s) auc(y, s))
  # vị trí: với ảnh dương là phần ảnh âm có điểm thấp hơn, với ảnh âm là phần ảnh dương có điểm cao hơn
  place <- apply(scores, 2, \(s) {
    all <- rank(s); v <- numeric(length(s))
    v[pos] <- (all[pos] - rank(s[pos])) / n
    v[!pos] <- 1 - (all[!pos] - rank(s[!pos])) / m
    v
  })
  centred <- sweep(place, 2, a)
  p <- rowsum(centred * pos, cluster); q <- rowsum(centred * !pos, cluster)
  k <- nrow(p); k1 <- length(unique(cluster[pos])); k0 <- length(unique(cluster[!pos]))
  cross <- crossprod(p, q) * k / (k - 1)
  list(auc = a, vcov = crossprod(p) * k1 / (k1 - 1) / m^2 + crossprod(q) * k0 / (k0 - 1) / n^2 + (cross + t(cross)) / (m * n))
}

# hiệu AUC (cột other trừ cột base), CI và p hai phía
delong_diff <- function(fit, other, base) {
  d <- unname(fit$auc[other] - fit$auc[base])
  se <- sqrt(fit$vcov[other, other] + fit$vcov[base, base] - 2 * fit$vcov[other, base])
  c(diff = d, lo = d - qnorm(0.975) * se, hi = d + qnorm(0.975) * se, p = if (d == 0) 1 else 2 * pnorm(-abs(d / se)))
}

# McNemar chính xác: b và c là số cặp bất đồng
mcnemar_p <- function(b, c) if (b + c == 0) 1 else binom.test(b, b + c)$p.value

ece <- function(y, p, bins = 15) {
  k <- pmin(floor(p * bins), bins - 1)
  sum(abs(rowsum(y - p, k))) / length(y)
}
