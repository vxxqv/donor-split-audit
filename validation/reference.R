# Independent group intersections for the bundled, synthetic assignment file.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2L) stop("usage: Rscript reference.R ASSIGNMENTS OUTPUT")
assignments <- read.delim(args[[1]], colClasses = "character", quote = "",
                          comment.char = "", na.strings = character(), check.names = FALSE)
assignments$source_line <- seq_len(nrow(assignments)) + 1L
keys <- list(donor = c("study", "donor"), sample = c("study", "sample"),
             section = c("study", "sample", "section"), cell = c("study", "sample", "cell"))
partitions <- c("train", "validation", "test")
results <- list()
for (fold_name in unique(assignments$fold)) {
    fold <- assignments[assignments$fold == fold_name, ]
    for (level in names(keys)) {
        columns <- keys[[level]]
        known <- fold[rowSums(fold[, columns] == "") == 0L, ]
        roles <- intersect(partitions, unique(known$role))
        if (length(roles) < 2L) next
        pairs <- combn(roles, 2L, simplify = FALSE)
        intersections <- lapply(pairs, function(pair) {
            a <- unique(known[known$role == pair[1], columns])
            b <- unique(known[known$role == pair[2], columns])
            merge(a, b, by = columns)
        })
        shared <- unique(do.call(rbind, intersections))
        if (nrow(shared) == 0L) next
        for (i in seq_len(nrow(shared))) {
            found <- merge(shared[i, , drop = FALSE], known, by = columns)
            for (role in intersect(partitions, found$role)) {
                lines <- found$source_line[found$role == role]
                results[[length(results) + 1L]] <- data.frame(
                    fold = fold_name, level = level,
                    key = paste(shared[i, columns], collapse = "/"),
                    role = role, first_line = min(lines), rows = length(lines)
                )
            }
        }
    }
}
if (!length(results)) stop("the synthetic fixture should contain crossings")
write.table(do.call(rbind, results), args[[2]], sep = "\t", row.names = FALSE, quote = FALSE)
