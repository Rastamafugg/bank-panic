; Boot only: twelve exact paper/font composites fit in the unused cache slot.
; The live path clips one 256-byte rectangle instead of painting it three times.
PHASE3_BAKE_POSTERS
        lda #PHASE3_POSTER_CACHE_PAGE
        sta GIME_PAR+1
        ldx #$3F80
        ldd #0
phase3_blank_row
        std ,x++
        cmpx #$4000
        blo phase3_blank_row
        clr P3_COUNTER
phase3_poster_build_number
        lda P3_COUNTER
        clrb
        addd #PHASE3_POSTER_BUILD_ADDR
        std P3_DEST
        tfr d,x
        ldu #PHASE3_HUD_TABLE+PHASE3_HUD_WANTED_POSTER_BACK*8
        lda ,u
        sta GIME_PAR+5
        ldu 1,u
        ldy #128
phase3_poster_fill
        ldd ,u++
        std ,x++
        leay -1,y
        bne phase3_poster_fill
        ldd P3_DEST
        addd #192
        std P3_DEST
        lda P3_COUNTER
        inca
        cmpa #10
        bhs phase3_poster_build_double
        tfr a,b
        ldx P3_DEST
        leax 2,x
        lbsr phase3_poster_build_digit
        bra phase3_poster_build_next
phase3_poster_build_double
        suba #10
        sta POSTER_RENDER_NUMBER
        ldx P3_DEST
        ldb #1
        lbsr phase3_poster_build_digit
        ldx P3_DEST
        leax 4,x
        ldb POSTER_RENDER_NUMBER
        lbsr phase3_poster_build_digit
phase3_poster_build_next
        inc P3_COUNTER
        lda P3_COUNTER
        cmpa #12
        blo phase3_poster_build_number
        rts
phase3_poster_build_digit
        pshs x
        addb #50
        lda #8
        mul
        ldx #PHASE3_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        puls x
        ldy #P3_ALPHA_MASK+128
        lda #8
        sta P3_ROW
phase3_poster_build_row
        lda #4
        sta P3_WIDTH
phase3_poster_build_byte
        ldb ,u+
        andb #$11
        ldb b,y
        andb #$44
        eorb #$BB
        stb ,x+
        dec P3_WIDTH
        bne phase3_poster_build_byte
        leax 4,x
        dec P3_ROW
        bne phase3_poster_build_row
        rts

