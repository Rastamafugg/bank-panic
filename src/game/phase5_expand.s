; Read compact strip indices from the end to avoid overwriting unread IDs.
        ldx #row_table+168
        ldy #row_table+840
        ldu #$2008+223*128
p5_strip
        leay -5,y
        stu 3,y
        leau -128,u
        lda ,-x
        tfr a,b
        lsra
        lsra
        lsra
        lsra
        adda #8
        sta ,y
        andb #15
        lda #32
        mul
        ; 544 = 512 + 32. Each row starts on a 32-byte boundary.
        pshs d
        lda ,x
        anda #15
        lsla
        adda #$a0
        clrb
        addd ,s++
        std 1,y
        cmpx #row_table
        bhi p5_strip
; Generate page/address triples for the linear 32-byte screen dictionary.
        ldx #PHASE3_SCREEN_TILE_TABLE
        ldy #$A000
        lda #$2C
p5_tile
        sta ,x+
        sty ,x++
        leay 32,y
        cmpy #$C000
        blo p5_tile_next
        ldy #$A000
        inca
p5_tile_next
        cmpx #PHASE3_SCREEN_TILE_TABLE+3*PHASE3_SCREEN_TILE_COUNT
        blo p5_tile
        ldx #p5_blocks
p5_block
        lda ,x+
        bmi p5_expanded
        stx P3_PATCH
        sta GIME_PAR+2
        ldu #$4000
p5_record
        lda ,u+
        beq p5_next_block
        sta GIME_PAR+5
        ldy ,u++
        lda ,u+
        sta P3_TEMP
        anda #63
        sta GIME_PAR+1
        ldx ,u++
        ; Use the not-yet-built alpha table as the byte translation LUT.
        pshs x,y
        ldy #P3_ALPHA_MASK
        clrb
p5_lut
        tfr b,a
        tst P3_TEMP
        bmi p5_lo_first
        lsra
        lsra
        lsra
        lsra
p5_lo_first
        anda #15
        lda a,u
        lsla
        lsla
        lsla
        lsla
        sta P3_ROW
        tfr b,a
        tst P3_TEMP
        bpl p5_hi_last
        lsra
        lsra
        lsra
        lsra
p5_hi_last
        anda #15
        lda a,u
        ora P3_ROW
        sta ,y+
        incb
        bne p5_lut
        puls x,y
        leau 16,u
        stu P3_DEST
        leau 336,u
        lda #112
        sta P3_ROW
        bra p5_row
p5_next_block
        ldx P3_PATCH
        bra p5_block
p5_expanded
        lda #$16
        sta GIME_PAR+4
        lbsr p3_build_alpha_masks
        bra p5_done
p5_blocks
        include "pose_pages.inc"
p5_row
        lda #3
        sta P3_WIDTH
p5_group
        pshs x
        ldx P3_DEST
        lda ,x+
        stx P3_DEST
        sta P3_LOOP
        puls x
        ldb #8
p5_pixel
        tst P3_TEMP
        bmi p5_reverse
        lda ,x+
        bra p5_lookup
p5_reverse
        lda ,x
        leax -1,x
p5_lookup
        pshs x
        ldx #P3_ALPHA_MASK+128
        eora #128
        lda a,x
        puls x
        lsl P3_LOOP
        bcc p5_store
        eora ,u+
p5_store
        sta ,y+
        decb
        bne p5_pixel
        dec P3_WIDTH
        bne p5_group
        tst P3_TEMP
        bpl p5_advance
        leax 48,x
p5_advance
        dec P3_ROW
        bne p5_row
        lbra p5_record
p5_done
