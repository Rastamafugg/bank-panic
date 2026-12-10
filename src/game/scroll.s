; Every source row is contiguous: 432 circular bytes + 112-byte repeat.
; Only the stack-blast interval masks interrupts. Restore S before unmasking.
draw_rows
        lda GIME_PAR+5
        sta SAVED_PAR
draw_row
        ldx ROW_TABLE_PTR
        lda ,x+
        sta GIME_PAR+5
        ldd ,x++
        addd DRAW_SCROLL
        std COPY_SRC
        ldd ,x++
        std COPY_DST
        stx ROW_TABLE_PTR
        ldu COPY_SRC
        ldy COPY_DST
        ldd ,u
        std ,y
        ldd 2,u
        std 2,y
        leau 106,u
        orcc #$50
        sts SAVED_S
        leas 112,y
        include "blast.inc"
        lds SAVED_S
        tst RUNTIME_READY
        beq draw_still_booting
        andcc #$EF
draw_still_booting
        dec ROWS_LEFT
        lbne draw_row
        lda SAVED_PAR
        sta GIME_PAR+5
        rts
