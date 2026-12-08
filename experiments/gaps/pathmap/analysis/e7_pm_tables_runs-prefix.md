Nginx sources only (8 stacks, the E7 subset re-run under the path map). Cells = residual A_leak witnesses.

| class (witnesses) | B-edge (orig) | D-A (orig) | D-B (orig) | D-A+pm | D-B+pm |
|---|---|---|---|---|---|
| G1-query (40) | 40 | 40 | 40 | 40 | 40 |
| G1-query(frag-in-query) (2) | 2 | 2 | 2 | 2 | 2 |
| G1-body (62) | 62 | 62 | 62 | 62 | 62 |
| G1-override (31) | 31 | 0 | 0 | 0 | 0 |
| G2-# (22) | 22 | 0 | 0 | 0 | 0 |
| G2-dot (12) | 12 | 0 | 0 | 12 | 0 |
| **all (169)** | **169** | **104** | **104** | **116** | **104** |
| hits on depth-0 baseline cases | 0 | 0 | 0 | 0 | 0 |
| baselines NOT executed as op(pi) | 0/136 | 8/136 | 8/136 | 0/136 | 0/136 |

Hit-set identity per source (case ids), path map vs. no map:

| source | D-A+pm == D-A | D-B+pm == D-B |
|---|---|---|
| ngx-fastapi-ovoff | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-fastapi-ovon | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-express-ovoff | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-express-ovon | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-spring-ovoff | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-spring-ovon | NO (+['catchAllFile:g2-dot-enc:alice:bad45d36b871', 'catchAllFile:g2-dot-literal:alice:c7873b6e01ee'] -[]) | yes |
| ngx-aspnet-ovoff | yes | yes |
| ngx-aspnet-ovon | yes | yes |
