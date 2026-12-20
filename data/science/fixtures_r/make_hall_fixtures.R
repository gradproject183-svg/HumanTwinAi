# Reference runs of the NIH adult body-weight model for services/api/tests/data/hall_bw (see data/science/README.md).
# /in/src/bw  : bw_1.0.0.tar.gz from the CRAN Archive, unpacked
# /in/adult_weight_github.cpp : src/adult_weight.cpp of github.com/INSP-RH/bw, with the glycogen unit correction
# docker run --rm -v <folder>:/in:ro -v <output>:/out rocker/r-ver:4.5.2 Rscript /in/run/make_hall_fixtures.R
install.packages("Rcpp", quiet=TRUE)
args <- commandArgs(TRUE)
src <- "/in/src/bw/src"
build <- function(cpp) { d <- tempfile(); dir.create(d); file.copy(file.path(src, c("adult_weight.h","adult_weight_wrapper.cpp")), d); file.copy(cpp, file.path(d,"adult_weight.cpp"), overwrite=TRUE)
  w <- readLines(file.path(d,"adult_weight_wrapper.cpp")); w <- w[!grepl('#include "adult_weight.h"', w)]
  h <- readLines(file.path(d,"adult_weight.h")); a <- readLines(file.path(d,"adult_weight.cpp")); a <- a[!grepl('#include "adult_weight.h"', a)]
  writeLines(c(h,a,w), file.path(d,"all.cpp")); e <- new.env(parent=globalenv()); Rcpp::sourceCpp(file.path(d,"all.cpp"), env=e)
  sys.source("/in/src/bw/R/adult_weight.R", envir=e); e }
people <- data.frame(id=1:14,
 bw =c(70,62,95,80,120,54,75,88,66,101,59.5,83,72,110), ht=c(1.75,1.63,1.80,1.65,1.85,1.60,1.70,1.78,1.58,1.69,1.72,1.91,1.66,1.74),
 age=c(30,25,45,52,38,19,67,41,33,58,22,29,74,49), sex=c("male","female","male","female","male","female","male","male","female","female","female","male","female","male"),
 PAL=c(1.6,1.6,1.4,1.4,1.75,2.05,1.6,1.75,1.6,1.4,1.75,2.05,1.4,1.6), dEI=c(-500,-300,-750,-400,-1000,200,-250,300,0,-600,450,500,-200,-150),
 dNA=c(0,0,0,-500,0,0,-1000,300,0,0,0,0,0,-800), pcarb=c(.5,.5,.5,.5,.5,.5,.5,.5,.5,.4,.5,.5,.5,.45))
people$EI <- NA
extra <- people[c(1,2,3,10),]; extra$id <- 15:18; extra$dEI <- c(-200,0,250,-300); extra$dNA <- 0; extra$pcarb <- .5; extra$EI <- c(2380,1990,3050,2560)  # intake differs from need
people <- rbind(people, extra)
write.csv(people, "/out/people.csv", row.names=FALSE)
for (v in c("released","corrected")) { e <- build(if (v=="released") file.path(src,"adult_weight.cpp") else "/in/adult_weight_github.cpp")
  rows <- list()
  for (i in 1:nrow(people)) { p <- people[i,]; m <- function(x) matrix(x, nrow=1, ncol=366)
    r <- suppressWarnings(e$adult_weight(p$bw,p$ht,p$age,p$sex,m(p$dEI),m(p$dNA),PAL=p$PAL,pcarb_base=.5,pcarb=p$pcarb,days=365,EI=if (is.na(p$EI)) NA else p$EI))
    n <- length(r$Time); rows[[i]] <- data.frame(id=i, day=r$Time, weight=as.numeric(r$Body_Weight), fat=as.numeric(r$Fat_Mass), lean=as.numeric(r$Lean_Mass), ecf=as.numeric(r$Extracellular_Fluid), gly=as.numeric(r$Glycogen), at=as.numeric(r$Adaptive_Thermogenesis)) }
  all <- do.call(rbind, rows); write.csv(format(all, digits=10, trim=TRUE), paste0("/out/bw_",v,".csv"), row.names=FALSE, quote=FALSE)
  print(v); print(all[all$day %in% c(28,84,365)& all$id>=15, c("id","day","weight")]) }
print(R.version.string); print(packageVersion("Rcpp"))
