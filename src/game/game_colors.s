game_initialize_color_copy
        ; Build the three 256-byte colour maps once at boot. Keeping their
        ; 768 literal bytes out of page $34 also avoids the fixed $FE00 page.
        ldx #p3_gameover_colors
        ldy #$0E40
        lda #3
        sta P3_COUNTER
p3_initialize_color_variant
        lda ,x+
        sta P3_TEMP
        clrb
p3_initialize_color_maps
        stb P3_WIDTH
        tfr b,a
        lsra
        lsra
        lsra
        lsra
        bsr p3_color_nibble
        lsla
        lsla
        lsla
        lsla
        sta P3_ROW
        lda P3_WIDTH
        anda #15
        bsr p3_color_nibble
        ora P3_ROW
        sta ,y+
        incb
        bne p3_initialize_color_maps
        dec P3_COUNTER
        bne p3_initialize_color_variant
        rts
p3_color_nibble
        cmpa #8
        beq p3_color_replace
        cmpa #9
        beq p3_color_replace
        cmpa #11
        bne p3_color_return
p3_color_replace
        lda P3_TEMP
p3_color_return
        rts
p3_gameover_colors
        fcb 9,11,8
