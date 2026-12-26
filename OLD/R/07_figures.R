# 07_figures.R
# Figures 1 to 7 of the manuscript. Figures 1 to 4 are the game trees, 5 to 7 use the data.

library(dplyr)
library(ggplot2)

BLUE <- "#2a78d6"; ORANGE <- "#eb6834"; GREY <- "#b9b8b2"; INK <- "#1f1f1e"; MUTED <- "#6b6a66"
dec <- function(x, k = 0) gsub(".", ",", formatC(x, format = "f", digits = k), fixed = TRUE)   # Bulgarian decimal comma
num <- function(z) gsub("-", "−", gsub(".", ",", as.character(z), fixed = TRUE))
pay <- function(a, b) paste0("(", num(a), "; ", num(b), ")")
save_fig <- function(p, file, w, h) ggsave(file.path("output/figures", file), p, width = w, height = h, dpi = 220, bg = "white")

# ---------- game tree drawing ----------
# nodes: x, y, lab; edges: x, y, xend, yend, lab, spe, side; leaves: x, y, lab, spe
tree <- function(nodes, edges, leaves, title = NULL) {
  edges <- edges %>% mutate(lx = (x + xend) / 2 + ifelse(side == "l", -0.2, 0.25), ly = (y + yend) / 2,
                            hj = ifelse(side == "l", 1, 0))
  ggplot() +
    geom_segment(data = edges, aes(x, y, xend = xend, yend = yend, colour = spe, linetype = spe, linewidth = spe)) +
    geom_text(data = edges, aes(lx, ly, label = lab, hjust = hj, colour = spe), size = 3, lineheight = 0.9) +
    geom_point(data = nodes, aes(x, y), shape = 21, size = 10, fill = "white", colour = INK, stroke = 0.9) +
    geom_text(data = nodes, aes(x, y, label = lab), size = 3.6, fontface = "bold", colour = INK) +
    geom_label(data = leaves, aes(x, y - 0.25, label = lab, fill = spe), size = 3.1, label.size = 0.3,
               colour = INK, label.r = unit(0.12, "lines")) +
    scale_colour_manual(values = c(`TRUE` = BLUE, `FALSE` = MUTED), guide = "none") +
    scale_linetype_manual(values = c(`TRUE` = "solid", `FALSE` = "22"), guide = "none") +
    scale_linewidth_manual(values = c(`TRUE` = 1.2, `FALSE` = 0.5), guide = "none") +
    scale_fill_manual(values = c(`TRUE` = "#eaf2fc", `FALSE` = "#f3f3f1"), guide = "none") +
    coord_fixed(clip = "off") + theme_void() + labs(title = title) +
    theme(plot.title = element_text(size = 10, colour = INK), plot.margin = margin(8, 12, 8, 12))
}

# ---------- Figure 1, finite exchange (b = 3, c = 1) ----------
f1a <- tree(
  nodes = data.frame(x = c(2.2, 1.0), y = c(3.4, 1.9), lab = c("А", "Б")),
  edges = data.frame(x = c(2.2, 2.2, 1.0, 1.0), y = c(3.4, 3.4, 1.9, 1.9), xend = c(1.0, 3.4, 0.0, 2.0),
                     yend = c(1.9, 1.9, 0.4, 0.4), lab = c("подкрепя Б", "оценява\nнезависимо", "връща\nуслугата", "не връща"),
                     spe = c(FALSE, TRUE, FALSE, TRUE), side = c("l", "r", "l", "r")),
  leaves = data.frame(x = c(3.4, 0.0, 2.0), y = c(1.9, 0.4, 0.4), lab = c("(0; 0)", "(2; 2)", "(−1; 3)"), spe = c(TRUE, FALSE, FALSE)),
  title = "а) Размяна с известен край")
ring <- data.frame(id = c("А", "Б", "А", "Б", "В"), grp = c(1, 1, 2, 2, 2),
                   x = c(0, 0, 2.6, 2.6 + 0.9 * cos(pi / 2 + 2 * pi / 3), 2.6 + 0.9 * cos(pi / 2 + 4 * pi / 3)),
                   y = c(3.1, 1.3, 3.1, 2.2 + 0.9 * sin(pi / 2 + 2 * pi / 3), 2.2 + 0.9 * sin(pi / 2 + 4 * pi / 3)))
arrows_df <- rbind(data.frame(x = 0, y = 3.1, xend = 0, yend = 1.3, col = BLUE),
                   data.frame(x = 0, y = 1.3, xend = 0, yend = 3.1, col = BLUE),
                   data.frame(x = ring$x[3:5], y = ring$y[3:5], xend = ring$x[c(4, 5, 3)], yend = ring$y[c(4, 5, 3)], col = ORANGE))
shrink <- 0.3                                          # stop arrows at the edge of the node circles
len <- sqrt((arrows_df$xend - arrows_df$x)^2 + (arrows_df$yend - arrows_df$y)^2)
arrows_df <- arrows_df %>% mutate(dx = (xend - x) / len, dy = (yend - y) / len,
                                  x = x + shrink * dx, y = y + shrink * dy, xend = xend - shrink * dx, yend = yend - shrink * dy)
f1b <- ggplot() +
  geom_curve(data = arrows_df, aes(x, y, xend = xend, yend = yend), colour = arrows_df$col, curvature = 0.25,
             linewidth = 0.7, arrow = arrow(length = unit(0.12, "inches"), type = "closed")) +
  geom_point(data = ring, aes(x, y), shape = 21, size = 9, fill = "white", colour = INK) +
  geom_text(data = ring, aes(x, y, label = id), fontface = "bold", size = 3.5) +
  annotate("text", x = c(0, 2.6), y = 0.55, size = 2.9, colour = MUTED, lineheight = 0.9,
           label = c("двойка\nизмаменият наказва сам", "пръстен\nизмаменият не може да\nнакаже измамника")) +
  coord_fixed(xlim = c(-1.2, 3.8), ylim = c(-0.1, 3.5), clip = "off") + theme_void() +
  labs(title = "б) Двойка и пръстен") + theme(plot.title = element_text(size = 10, colour = INK))
png("output/figures/fig1_qpq.png", width = 9.2, height = 3.9, units = "in", res = 220)
grid::grid.newpage()
grid::pushViewport(grid::viewport(layout = grid::grid.layout(1, 2, widths = grid::unit(c(1.45, 1), "null"))))
print(f1a, vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 1))
print(f1b, vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 2))
invisible(dev.off())

# ---------- Figure 2, sponsorship ladder solved by backward induction ----------
g <- 3; cst <- 1; l <- 2; kc <- 1; v <- 1.5          # promotion value, cost of support, loyalty value and cost, private value at the top
# at the last step the candidate is independent (no further jury), the advisor supports because v > cst;
# at earlier steps loyalty is kept because the next promotion (3) exceeds the cost of loyalty (1)
accR <- c(0, 1, 2); accK <- c(0, 2, 4)                  # payoffs accumulated before each step on the equilibrium path
nodes <- data.frame(x = c(0, 1.6, 3.8, 5.4, 7.6, 9.2), y = 2.6, lab = rep(c("Р", "К"), 3))
edges <- rbind(
  data.frame(x = nodes$x[c(1, 3, 5)], y = 2.6, xend = nodes$x[c(2, 4, 6)], yend = 2.6, lab = "", spe = TRUE, side = "l"),
  data.frame(x = nodes$x[c(2, 4)], y = 2.6, xend = nodes$x[c(3, 5)], yend = 2.6, lab = "", spe = TRUE, side = "l"),
  data.frame(x = 9.2, y = 2.6, xend = 10.8, yend = 2.6, lab = "", spe = FALSE, side = "l"),
  data.frame(x = nodes$x[c(1, 3, 5)], y = 2.6, xend = nodes$x[c(1, 3, 5)], yend = 1.05, lab = "", spe = FALSE, side = "l"),
  data.frame(x = nodes$x[c(2, 4, 6)], y = 2.6, xend = nodes$x[c(2, 4, 6)], yend = 1.05, lab = "", spe = c(FALSE, FALSE, TRUE), side = "r"))
leaves <- data.frame(x = c(nodes$x[c(1, 3, 5)], nodes$x[c(2, 4, 6)], 11.1), y = c(rep(1.05, 6), 2.95),
                     lab = c(pay(accR, accK), pay(accR - cst + c(0, 0, v), accK + g), pay(accR[3] - cst + v + l, accK[3] + g - kc)),
                     spe = c(rep(FALSE, 5), TRUE, FALSE))
f2 <- tree(nodes, edges, leaves) +
  annotate("text", x = c(0.8, 4.6, 8.4), y = 3.25, label = c("гл. асистент", "доцент", "професор"), size = 3.1, colour = INK) +
  annotate("text", x = c(0.8, 4.6, 8.4, 2.7, 6.5), y = 2.78, size = 2.8, colour = BLUE,
           label = c(rep("подкрепя", 3), "лоялен", "лоялен")) +
  annotate("text", x = 10.0, y = 2.78, label = "лоялен", size = 2.8, colour = MUTED) +
  annotate("text", x = nodes$x[c(1, 3, 5)] - 0.12, y = 1.8, label = "блокира", hjust = 1, size = 2.8, colour = MUTED) +
  annotate("text", x = nodes$x[c(2, 4, 6)] + 0.12, y = 1.8, label = "независим", hjust = 0, size = 2.8,
           colour = c(MUTED, MUTED, BLUE))
save_fig(f2, "fig2_ladder.png", 9.6, 3.4)

# ---------- Figure 3, gaming the threshold ----------
f3 <- tree(
  nodes = data.frame(x = c(3.0, 1.3, 4.7), y = c(3.2, 1.7, 1.7), lab = c("К", "Ж", "Ж")),
  edges = data.frame(x = c(3, 3, 1.3, 1.3, 4.7, 4.7), y = c(3.2, 3.2, 1.7, 1.7, 1.7, 1.7),
                     xend = c(1.3, 4.7, 0.5, 2.1, 3.9, 5.5), yend = c(1.7, 1.7, 0.25, 0.25, 0.25, 0.25),
                     lab = c("сериозно изследване\n(скъпо, бавно)", "бързи текстове\nточно до прага", "приема", "отхвърля", "приема", "отхвърля"),
                     spe = c(FALSE, TRUE, FALSE, FALSE, TRUE, FALSE), side = c("l", "r", "l", "r", "l", "r")),
  leaves = data.frame(x = c(0.5, 2.1, 3.9, 5.5), y = 0.25, lab = c("(5; 1)", "(−5; −1)", "(9; 1)", "(−1; −2)"),
                      spe = c(FALSE, FALSE, TRUE, FALSE))) +
  annotate("text", x = 6.4, y = 3.0, hjust = 0, vjust = 1, size = 2.9, colour = MUTED, lineheight = 0.95,
           label = "Журито проверява само\nминималните изисквания.\nОтхвърляне на кандидат,\nкойто ги покрива, носи\nобжалване и конфликт.") +
  coord_fixed(xlim = c(-0.4, 9), clip = "off")
save_fig(f3, "fig3_metrics.png", 8.6, 3.6)

# ---------- Figure 4, investment with and without a ban ----------
ban <- function(title, inv, notinv, spe_inv) tree(
  nodes = data.frame(x = 2, y = 2.4, lab = "Ф"),
  edges = data.frame(x = 2, y = 2.4, xend = c(0.9, 3.1), yend = 0.9, lab = c("инвестира\nв докторанта", "не\nинвестира"),
                     spe = c(spe_inv, !spe_inv), side = c("l", "r")),
  leaves = data.frame(x = c(0.9, 3.1), y = 0.9, lab = c(inv, notinv), spe = c(spe_inv, !spe_inv)), title = title) +
  coord_fixed(xlim = c(-0.6, 4.6), ylim = c(0.2, 3), clip = "off")
png("output/figures/fig4_ban.png", width = 9.0, height = 3.1, units = "in", res = 220)
grid::grid.newpage()
grid::pushViewport(grid::viewport(layout = grid::grid.layout(1, 2)))
print(ban("а) Собствените докторанти могат да останат", "(2; 0)", "(1; 0)", TRUE), vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 1))
print(ban("б) Забрана, всички напускат", "(−1; 4)", "(0; 1)", FALSE), vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 2))
invisible(dev.off())

# ---------- Figure 5, inbreeding by faculty ----------
desc <- readRDS("output/descriptives.rds")
f5d <- desc$by_fac %>% filter(n_strict >= 18) %>%
  mutate(lab = gsub("Факултет по |факултет", "", faculty) %>% trimws(),
         lab = recode(lab, "науки за образованието и изкуствата" = "Науки за образованието и изкуствата"),
         lab = paste0(toupper(substr(lab, 1, 1)), substr(lab, 2, nchar(lab))),
         lab = reorder(lab, strict), feba = grepl("Стопански", faculty))
f5 <- ggplot(f5d, aes(100 * strict, lab, fill = feba)) +
  geom_col(width = 0.62) +
  geom_text(aes(label = paste0(round(100 * strict), "%  (n=", n_strict, ")")), hjust = -0.08, size = 2.8, colour = INK) +
  scale_fill_manual(values = c(`FALSE` = BLUE, `TRUE` = ORANGE), guide = "none") +
  scale_x_continuous(limits = c(0, 118), breaks = c(0, 25, 50, 75, 100), expand = c(0, 0)) +
  labs(x = "Дял на преподавателите с докторска степен от СУ, %", y = NULL) +
  theme_minimal(base_size = 9) + theme(panel.grid.major.y = element_blank(), panel.grid.minor = element_blank())
save_fig(f5, "fig5_faculty.png", 7.6, 4.6)

# ---------- Figure 6, network results against the benchmark ----------
nw <- readRDS("output/network.rds"); o <- nw$obs; B <- nw$B
k6 <- c("adv_ca", "adv_doc", "adv_prof", "repeat_share")
f6a_d <- data.frame(x = factor(c("ръководител\nгл. асистент", "ръководител\nдоцент", "ръководител\nпрофесор", "повторен\nоценител"),
                               levels = c("ръководител\nгл. асистент", "ръководител\nдоцент", "ръководител\nпрофесор", "повторен\nоценител")),
                    obs = 100 * o[k6], ben = 100 * colMeans(B[, k6]),
                    lo = 100 * apply(B[, k6], 2, quantile, 0.025), hi = 100 * apply(B[, k6], 2, quantile, 0.975))
f6a <- ggplot(f6a_d, aes(x)) +
  geom_col(aes(y = obs, fill = "наблюдавано"), width = 0.36, position = position_nudge(x = -0.19)) +
  geom_col(aes(y = ben, fill = "случайно жури"), width = 0.36, position = position_nudge(x = 0.19)) +
  geom_errorbar(aes(ymin = lo, ymax = hi), width = 0.08, colour = MUTED, position = position_nudge(x = 0.19)) +
  geom_text(aes(y = obs + 2, label = paste0(round(obs), "%")), size = 2.8, position = position_nudge(x = -0.19)) +
  scale_fill_manual(values = c("наблюдавано" = BLUE, "случайно жури" = GREY), name = NULL) +
  scale_y_continuous(limits = c(0, 84), expand = c(0, 0)) +
  labs(x = NULL, y = "Дял на журитата, %", title = "а) Ръководители и повторни оценители") +
  theme_minimal(base_size = 9) + theme(legend.position = c(0.32, 0.95), legend.direction = "horizontal", legend.key.size = unit(0.35, "cm"),
                                       panel.grid.major.x = element_blank(), panel.grid.minor = element_blank(),
                                       plot.title = element_text(size = 9.5))
k6b <- c("recip", "cycles3", "trans")
f6b_d <- data.frame(x = factor(c("взаимни\nдвойки", "пръстени\nот трима", "йерархични\nтриади"),
                               levels = c("взаимни\nдвойки", "пръстени\nот трима", "йерархични\nтриади")),
                    r = o[k6b] / colMeans(B[, k6b]),
                    lo = apply(B[, k6b], 2, quantile, 0.025) / colMeans(B[, k6b]),
                    hi = apply(B[, k6b], 2, quantile, 0.975) / colMeans(B[, k6b]), below = c(FALSE, TRUE, FALSE))
f6b <- ggplot(f6b_d, aes(x)) +
  geom_hline(yintercept = 1, linetype = "33", colour = MUTED) +
  geom_linerange(aes(ymin = lo, ymax = hi), linewidth = 5, colour = GREY) +
  geom_point(aes(y = r, colour = below), size = 3) +
  geom_text(aes(y = r, label = paste0(dec(r, 1), "×")), nudge_x = 0.22, size = 2.9) +
  scale_colour_manual(values = c(`FALSE` = BLUE, `TRUE` = ORANGE), guide = "none") +
  scale_y_continuous(limits = c(0, 2.4), labels = function(x) dec(x, 1)) +
  labs(x = NULL, y = "Наблюдавано / очаквано", title = "б) Мрежови мотиви спрямо случайния модел") +
  theme_minimal(base_size = 9) + theme(panel.grid.major.x = element_blank(), panel.grid.minor = element_blank(),
                                       plot.title = element_text(size = 9.5))
png("output/figures/fig6_network.png", width = 9.4, height = 3.6, units = "in", res = 220)
grid::grid.newpage()
grid::pushViewport(grid::viewport(layout = grid::grid.layout(1, 2, widths = grid::unit(c(1.25, 1), "null"))))
print(f6a, vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 1))
print(f6b, vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 2))
invisible(dev.off())

# ---------- Figure 7, bunching at the thresholds ----------
h <- function(x, bw, thr, lab, title, cap) ggplot(data.frame(x = pmin(x, cap)), aes(x)) +
  geom_histogram(binwidth = bw, boundary = 0, closed = "left", fill = BLUE, colour = "white", linewidth = 0.2) +
  geom_vline(xintercept = thr, colour = ORANGE, linewidth = 0.8) +
  annotate("text", x = thr * 0.96, y = Inf, vjust = 1.5, hjust = 1, label = lab, colour = ORANGE, size = 3) +
  labs(x = "Декларирани точки", y = "Брой", title = title) +
  theme_minimal(base_size = 9) + theme(panel.grid.minor = element_blank(), panel.grid.major.x = element_blank(),
                                       plot.title = element_text(size = 9.5))
png("output/figures/fig7_bunching.png", width = 9.2, height = 3.3, units = "in", res = 220)
grid::grid.newpage()
grid::pushViewport(grid::viewport(layout = grid::grid.layout(1, 2)))
print(h(desc$x1, 5, 80, "праг 80 т.", paste0("а) Докторска степен (n=", length(desc$x1), ")"), 200),
      vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 1))
print(h(desc$x2, 25, 400, "праг 400 т.", paste0("б) Доцент (n=", length(desc$x2), ")"), 1200),
      vp = grid::viewport(layout.pos.row = 1, layout.pos.col = 2))
invisible(dev.off())
cat("Figures written to output/figures\n")
