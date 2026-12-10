        pragma nodollarlocal,6809
        include "dp.inc"
        org $E000
core_entry
        bra core_entry
        fill $00,$FEF7-*
        jmp $FE00
        fill $00,$FFF8-*
        fdb IRQ_VECTOR,0,0,0
