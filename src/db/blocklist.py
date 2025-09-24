from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from db.database import Blocklist, db
import uuid
from typing import List, Optional

class BlocklistService:
    @staticmethod
    def add_address(address: str) -> dict:
        """Add an address to the blocklist"""
        session: Session = db.get_session()
        try:
            # Check if address already exists
            existing = session.query(Blocklist).filter(Blocklist.address == address.lower()).first()
            if existing:
                return {
                    'success': False,
                    'message': 'Address already exists in blocklist',
                    'data': existing.to_dict()
                }
            
            # Create new blocklist entry
            new_entry = Blocklist(
                id=str(uuid.uuid4()),
                address=address.lower()
            )
            
            session.add(new_entry)
            session.commit()
            
            return {
                'success': True,
                'message': 'Address added to blocklist successfully',
                'data': new_entry.to_dict()
            }
            
        except IntegrityError:
            session.rollback()
            return {
                'success': False,
                'message': 'Address already exists in blocklist'
            }
        except Exception as e:
            session.rollback()
            return {
                'success': False,
                'message': f'Error adding address: {str(e)}'
            }
        finally:
            session.close()
    
    @staticmethod
    def remove_address(address: str) -> dict:
        """Remove an address from the blocklist"""
        session: Session = db.get_session()
        try:
            entry = session.query(Blocklist).filter(Blocklist.address == address.lower()).first()
            if not entry:
                return {
                    'success': False,
                    'message': 'Address not found in blocklist'
                }
            
            session.delete(entry)
            session.commit()
            
            return {
                'success': True,
                'message': 'Address removed from blocklist successfully'
            }
            
        except Exception as e:
            session.rollback()
            return {
                'success': False,
                'message': f'Error removing address: {str(e)}'
            }
        finally:
            session.close()
    
    @staticmethod
    def get_all_addresses() -> List[dict]:
        """Get all addresses in the blocklist"""
        session: Session = db.get_session()
        try:
            entries = session.query(Blocklist).order_by(Blocklist.createdAt.desc()).all()
            return [entry.to_dict() for entry in entries]
        except Exception as e:
            print(f"Error fetching blocklist: {str(e)}")
            return []
        finally:
            session.close()
    
    @staticmethod
    def is_address_blocked(address: str) -> bool:
        """Check if an address is in the blocklist"""
        session: Session = db.get_session()
        try:
            entry = session.query(Blocklist).filter(Blocklist.address == address.lower()).first()
            return entry is not None
        except Exception as e:
            print(f"Error checking blocklist: {str(e)}")
            return False
        finally:
            session.close()